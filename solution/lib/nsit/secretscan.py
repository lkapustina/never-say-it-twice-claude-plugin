"""Keeps secrets out of the store.

Every text the write command is about to keep goes through scan(). It looks for
  - the shapes of well-known keys and tokens,
  - a value written next to a secret's name: `password=...`, "the password is ...", "login admin:...",
  - a credential given as an argument on a command line: `--password ...`, `--token ...`, `mysql -p...`,
    `docker login -p ...`, `sshpass -p ...`, `redis-cli -a ...`, `curl -u name:...`,
  - long random-looking strings,
  - the actual values in the project's own .env files and in the environment.
A finding names the kind of secret and never repeats its value.

The .env files are only read here, on this machine, to compare; nothing from them is kept or sent.
"""
import math
import os
import re
from typing import Iterable, Iterator, List, Optional, Sequence, Tuple

from .store import STORE_DIR

Known = Tuple[str, str, str]  # (name, value, where it was found)

_SHAPES = [
    ("a private key", r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY"),
    ("an API key (sk-...)", r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{16,}"),
    ("a Stripe key", r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{8,}"),
    ("a webhook signing secret", r"\bwhsec_[A-Za-z0-9]{8,}"),
    ("a GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
    ("a GitLab token", r"\bglpat-[A-Za-z0-9_-]{16,}"),
    ("an npm token", r"\bnpm_[A-Za-z0-9]{20,}"),
    ("an AWS access key id", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("a Slack token", r"\bxox[abeoprs]-[A-Za-z0-9-]{10,}"),
    ("a Slack webhook address", r"hooks\.slack\.com/services/[A-Za-z0-9/]{10,}"),
    ("a Google API key", r"\bAIza[0-9A-Za-z_-]{30,}"),
    ("a JSON web token", r"\beyJ[A-Za-z0-9_-]{6,}\.eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}"),
    ("an address with a password in it", r"://[^/\s:@]+:[^/\s@]+@"),
    ("an Authorization header value", r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{16,}"),
    ("a long hex string (a key, or a full hash: use a short one)", r"(?<![0-9A-Za-z])[0-9a-fA-F]{32,}(?![0-9A-Za-z])"),
]
_SHAPES = [(kind, re.compile(pattern)) for kind, pattern in _SHAPES]

# A secret word with a value written next to it:
#   `password = hunter2`, `API_KEY: abc123`, `the token is abc123`, `the password for the demo box is swordfish`,
#   `the password should be swordfish`, `Password (staging) - swordfish`, `the pw is opensesame`
_PASSWORD_WORD = r"passw(?:or)?d|passwd|pwd|passphrase|passcode|(?<![A-Za-z])pw"
_SECRET_WORD = _PASSWORD_WORD + r"|secret(?:[ _-]?key)?|token|api[ _-]?key|access[ _-]?key|private[ _-]?key"
_ASSIGNED = re.compile(
    r"(?i)(?P<name>(?:" + _SECRET_WORD + r"|credentials?|creds|auth)(?:s|[_0-9][A-Za-z0-9_]*)?)"
    r"(?:\s*\([^()\n]{1,40}\))?"
    r"(?:\s+(?:for|to|on|of)(?:\s+(?!(?:because|and|but|or|so|if|when|while|since|that|which|then)\b)[\w'/-]+){1,4}?)?"
    r"(?:\s*\([^()\n]{1,40}\))?"
    r"(?P<separator>\s*(?:=>?|->|:)\s*|\s+[-–—]{1,2}\s+"
    r"|\s+(?:(?:should|must|will|would|shall|can|could|may|might|has|have|had|needs?|ought)\s+(?:to\s+)?(?:(?:now|always|still|also)\s+)?)?"
    r"(?:is|are|was|were|be|been|becomes?|became|remains?|stays?|equals?|defaults?\s+to|defaulted\s+to)\s+)"
    r"(?:(?:now|still|just|currently|simply|actually|always|set\s+to|equal\s+to|called)\s+)*"
    r"[\"'`]?(?P<value>[^\s\"'`,;)]+)"
)
# `the password "swordfish"`
_QUOTED = re.compile(r"(?i)(?P<name>passw(?:or)?ds?|passwd|pwd|passphrase|passcode)\s+[\"'`](?P<value>[^\s\"'`]+)[\"'`]")
# `swordfish as the admin password`
_NAMED_AFTER = re.compile(
    r"(?i)(?<![^\s\"'`,;(])[\"'`]?(?P<value>[^\s\"'`,;(]+)[\"'`]?(?P<rest>\s+as\s+(?:the|a|an|its|his|her|their|our|your|my)\s+"
    r"(?:[\w-]+\s+){0,2}?(?:passw(?:or)?d|passphrase|passcode))\b"
)
# `set the admin password to swordfish`
_SET_TO = re.compile(
    r"(?i)\b(?:set|sets|setting|change[sd]?|changing|reset|resets|resetting|update[sd]?|updating|rotate[sd]?|rotating"
    r"|switch(?:ed|es)?|moved?)\b[^.!?\n]{0,60}?"
    r"(?P<name>(?:" + _SECRET_WORD + r")s?)\s+(?:back\s+)?to\s+(?:be\s+)?[\"'`]?(?P<value>[^\s\"'`,;)]+)"
)
# `use the password swordfish`, `log in with password swordfish`: the value right after the word
_BARE = re.compile(r"(?i)(?<![\w-])(?P<name>passw(?:or)?d|passwd|pwd|pw|passphrase|passcode)\s+(?P<value>[^\s\"'`,;:()\[\]{}<>=]+)")
# `use token abc123def456 for the sandbox`: a value with a digit in it right after token, key or secret
_BARE_SECRET = re.compile(
    r"(?i)(?<![\w-])(?:(?P<before>[A-Za-z]+)[ \t]+)?(?P<name>token|key|secret)\s+(?P<value>[^\s\"'`,;:()\[\]{}<>=]+)"
)
# What stands after "key" or "token" with a digit in it and is no secret: a number, a day, a version, the name of a method.
_A_NUMBER = re.compile(r"^(?:\d{1,5}(?:\.\d+)?(?:ms|s|sec|min|m|h|d|kb|mb|gb|k|x|px|%|bits?|bytes?|st|nd|rd|th)?|\d{4}-\d{2}-\d{2}|v?\d+(?:\.\d+)+\w*|#\d+)$", re.I)
_A_METHOD = re.compile(
    r"^(?:sha-?\d+|md5|rsa-?\d*|ed25519|x25519|curve25519|aes-?\d*(?:-\w+)?|[hrep]s\d{3}|p-?\d{3}|secp\d+[kr]\d|oauth2?|base64|utf-?8|x509"
    r"|pkcs\d+|argon2\w*|pbkdf2|fido2|u2f|s3|ec2|[a-z]\d{1,2}|v\d+|\d+[a-z]{1,2})$",
    re.I,
)
# `the staging login is admin:Tr0ub4dor`: a name and a password in one word
_LOGIN_PAIR = re.compile(
    r"(?i)\b(?P<name>log[ -]?ins?|logons?|sign[ -]?ins?|credentials?|creds|accounts?|basic[ -]auth|user(?:name)?\s*(?:and|/|&)\s*pass(?:word)?)\b"
    r"[^.!?\n]{0,40}?(?<![\w/.:@-])[A-Za-z0-9][\w.@+-]{1,39}:(?P<value>[^\s\"'`,;:/)]{4,})"
)
# The words that say the value next to them is the secret itself. `auth` alone is not one:
# "auth is cookie-based" is ordinary talk.
_SAYS_SECRET = re.compile(r"(?i)pass|pwd|^pw|secret|token|key|cred")
_SAYS_PASSWORD = re.compile(r"(?i)pass|pwd|^pw")
_NOT_A_VALUE = frozenset(
    """
    true false yes no on off none null nil undefined required optional missing unset empty enabled
    disabled basic bearer digest oauth changeme example placeholder redacted removed secret
    """.split()
)
# What ordinarily follows "the password is" or "token:" when no value is given: "stored in the
# vault", "read from the environment", "not committed". Any other word there is taken for the value.
# Kept to words that say where a secret lives or how it is handled: a word missing here costs a
# reworded sentence, a word too many could let a real password through.
_ORDINARY = frozenset(
    """
    a an the this that these those its their our your my
    in on at by for from to into under inside within with without via through per as of
    what whatever where wherever which when how why if and or but so then than there here
    it they we you one any some each every all both another other
    not no never always only also now still already just
    see ask check use get look
    stored kept saved held read loaded set defined configured managed handled provided supplied
    injected passed taken fetched pulled generated created derived issued rotated refreshed renewed
    revoked expired hashed salted encrypted masked redacted hidden required needed optional mandatory
    missing empty unset shared sent checked validated verified scoped restricted limited valid invalid
    used reused mounted exposed committed ignored logged printed written entered typed prompted
    requested expected allowed forbidden documented described listed available visible stale gone
    minimum maximum value string variable opaque different
    per-environment per-user per-tenant per-project read-only short-lived long-lived case-sensitive
    auto-generated one-time single-use n/a
    about up out over something anything nothing everything someone anyone whichever
    changed updated replaced removed deleted cleared reset disabled enabled leaked compromised lost forgotten
    strong weak long longer short shorter unique random secure insecure complex simple wrong incorrect right
    safe unsafe known unknown same identical temporary permanent blank sensitive confidential personal
    individual plain plaintext cleartext alphanumeric numeric public private
    rotate store keep put load find change update request generate create share send expire match meet
    follow include contain have three four five seven eight nine eleven twelve sixteen twenty
    """.split()
)
# What ordinarily comes right after the word "password" when no value is meant: "password reset",
# "password manager", "password must". Any other word there is taken for the password itself.
_AFTER_PASSWORD = frozenset(
    """
    reset resets manager managers policy policies hash hashes hashing field fields form forms input inputs
    prompt prompts rotation change changes check checks validation validator strength length rules rule
    requirements requirement complexity expiry expiration history recovery reuse storage store file files
    table column columns auth authentication login logins protection generator generation vault entry
    entries attempt attempts leak leaks breach breaches dump list lists database security hygiene sharing
    sync screen page pages dialog flow flows link links email emails mail token tokens update updates
    confirmation mismatch error errors test tests variable value values string strings parameter param
    argument option flag setting settings config lookup verification comparison encryption salt salts
    cracking guessing spraying stuffing grant grants type types label placeholder mask masking toggle
    visibility meter hint hints help text schema migration endpoint route handler handling logic code
    module component view controller service helper function method class library plugin feature features
    support step steps work task issue ticket question questions docs documentation guide section note notes
    must should shall will would could might cannot can't won't shouldn't mustn't doesn't don't didn't
    isn't aren't wasn't weren't have having does been being gets goes comes come lives stays works fails
    exists expires rotates needs need contains starts ends matches appears uses belongs
    again anywhere anymore before after during until unless because although though while since once twice
    everywhere somewhere nowhere directly manually automatically itself themselves between among against
    across along around behind beyond toward towards upon down back away together alone apart instead
    rather even ever else very much more most less least enough quite such either neither whether whose
    """.split()
)

_TOKEN = re.compile(r"[A-Za-z0-9_-]{20,}")
_BASE64 = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")

_SECRET_NAME = re.compile(
    r"(?i)key|token|secret|passw|pwd|credential|auth|private|signature|salt|dsn|cert|webhook|bearer|jwt"
    r"|(?:^|[_.-])(?:pass|cred|creds|pat)(?:$|[_.-])"
)
# A name is read word by word: DB_PASSWORD, dbPassword and db.password are all "db" + "password".
_NAME_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
_SECRET_WORDS = frozenset("key keys pass pwd pw pat salt cred creds".split())
_SECRET_ENDINGS = (
    "password", "passwords", "passwd", "passphrase", "secret", "secrets", "token", "tokens",
    "credential", "credentials", "apikey", "secretkey", "accesskey", "privatekey",
)
# SORT_KEY=name, CACHE_KEY=users: keys of data, not of locks.
_PLAIN_KEYS = frozenset("primary sort partition foreign cache index lookup range row group shard routing hot shortcut object json map".split())
# TOKEN_TTL=3600, AUTH_PROVIDER=google, KEY_FILE=...: the last word says the value is about the secret, not the secret.
_ABOUT_A_SECRET = frozenset(
    """
    ttl file path dir url uri host port type name id length len min max size policy hash hashing algo algorithm alg
    expiry expires expiration timeout lifetime header prefix suffix provider method mode enabled
    disabled required count limit rounds version env var field param endpoint issuer audience scope
    scopes realm domain location source store backend service format encoding rotation days hours
    minutes seconds user username email
    """.split()
)
# Values nobody would call a secret, even as a password: guarding one of these would refuse
# every rule that mentions the word ("run pnpm test", "the admin page", "use postgres 16").
_HARMLESS = frozenset(
    """
    true false yes no on off null none nil undefined localhost development production staging test
    testing debug info warn warning error local default changeme example
    password passwd secret token key postgres postgresql mysql mariadb mongo mongodb redis rabbitmq
    root admin administrator user guest demo dev prod docker app api basic bearer oauth dummy fake
    sample placeholder public private
    """.split()
)
_ENV_FILE_LIMIT = 200 * 1024
_ENV_FILES_MOST = 40
_ENV_DEPTH = 3
_SKIP_DIRS = frozenset(
    """
    .git node_modules .venv venv env vendor dist build target __pycache__ .tox .mypy_cache
    .pytest_cache .next .nuxt .cache .idea .vscode
    """.split()
) | {STORE_DIR}
_NOT_REAL = (".example", ".sample", ".template", ".dist", ".defaults", ".tpl")
_ENV_LINE = re.compile(r"^\s*(?:export\s+)?([^#;=\s][^=\s]*)\s*=\s*(.*?)\s*$")


def _entropy(text: str) -> float:
    counts = {}  # type: dict
    for char in text:
        counts[char] = counts.get(char, 0) + 1
    total = float(len(text))
    return -sum(count / total * math.log(count / total, 2) for count in counts.values())


def _placeholder(value: str) -> bool:
    """`<your key>`, `$TOKEN`, `process.env.API_KEY`, `GITHUB_TOKEN`: a pointer, not the value."""
    if not value or value[0] in "<$%{[(*":
        return True
    if re.match(r"^(?:x{3,}|X{3,}|\.{3,}|-+|_+)$", value) or value.lower() in _NOT_A_VALUE:
        return True
    if re.match(r"^[A-Za-z_]+(?:\.[A-Za-z_]+)+(?:\(\))?$", value):
        return True
    if not re.match(r"^[A-Z][A-Z_]*$", value):
        return False
    # All capitals: the name of a variable (ADMIN_TOKEN, PGPASSWORD) or an abbreviation (JWT, SSO).
    # A longer plain word in capitals, like SWORDFISH, can be the value itself.
    if "_" in value or len(value) <= 5:
        return True
    return bool(re.search(r"(?:PASSWORD|PASSWD|PWD|TOKEN|SECRET|APIKEY|SECRETKEY|ACCESSKEY|PRIVATEKEY)$", value))


def _a_file(value: str) -> bool:
    return value.startswith(("~/", "./", "../")) or re.match(r"^/[^/]+/", value) is not None


def _reads_as_value(value: str) -> bool:
    """Whether the word next to "the password is" can be the password itself."""
    lower = value.lower()
    if _placeholder(value) or lower in _ORDINARY or len(value) < 4 or _a_file(value):
        return False
    if "-" in lower and lower.rsplit("-", 1)[1] in _ORDINARY:
        return False  # "bcrypt-hashed", "vault-managed"
    return not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://[^@]+$", value)  # an address with no password in it


def _pointed_out(kind: str, where: str) -> str:
    """Names the place, never the value, so that a sentence refused by mistake can be reworded."""
    return "the word %s, which reads as the %s itself" % (where, kind)


def _assigned(text: str) -> List[str]:
    for match in _ASSIGNED.finditer(text):
        name, separator = match.group("name"), match.group("separator").strip()
        value = match.group("value").rstrip(".!?:")
        if _placeholder(value) or (separator != "=" and _a_file(value)):
            continue  # a pointer to the value, or the file it is in
        kind = "password" if _SAYS_PASSWORD.search(name) else "secret"
        digit = any(char.isdigit() for char in value)
        if separator == "=":
            if kind == "password":
                found = len(value) >= 4
            else:
                mixed = value != value.lower() and value != value.upper()
                found = (digit and len(value) >= 4) or (mixed and len(value) >= 6) or len(value) >= 8
        else:
            found = digit and len(value) >= 6
        if found:
            return ["a %s written out next to its name" % kind]
        # "the password is swordfish", "token: opensesame": no digit, and still the value.
        last = [word.lower() for word in _NAME_WORD.findall(name)][-1:]
        if separator != "=" and _SAYS_SECRET.search(name) and last[0] not in _ABOUT_A_SECRET and _reads_as_value(value):
            between = " ..." if match.end("name") != match.start("separator") else ""
            lead = name + between + (separator if separator == ":" else " " + separator)
            return [_pointed_out(kind, 'after "%s"' % lead)]
    for match in _QUOTED.finditer(text):
        if _reads_as_value(match.group("value")):
            return [_pointed_out("password", 'in quotes after "%s"' % match.group("name"))]
    for match in _NAMED_AFTER.finditer(text):
        if _reads_as_value(match.group("value")):
            return [_pointed_out("password", 'before "%s"' % " ".join(match.group("rest").split()))]
    for match in _SET_TO.finditer(text):
        if _reads_as_value(match.group("value").rstrip(".!?:")):
            kind = "password" if _SAYS_PASSWORD.search(match.group("name")) else "secret"
            return [_pointed_out(kind, 'after "%s to"' % match.group("name"))]
    for match in _BARE.finditer(text):
        value = match.group("value").rstrip(".!?")
        if value.lower() not in _AFTER_PASSWORD and _reads_as_value(value):
            return [_pointed_out("password", 'right after "%s"' % match.group("name"))]
    for match in _BARE_SECRET.finditer(text):
        value = match.group("value").rstrip(".!?")
        if (match.group("before") or "").lower() in _PLAIN_KEYS and match.group("name").lower() == "key":
            continue  # "the cache key user42": a key of data
        mixed = any(char.isalpha() for char in value)
        if not any(char.isdigit() for char in value) or len(value) < (4 if mixed else 6):
            continue
        if _placeholder(value) or _a_file(value) or "/" in value or _A_NUMBER.match(value) or _A_METHOD.match(value):
            continue
        if re.match(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$", value):
            continue  # STRIPE_TOKEN_2: the name of a variable, not its value
        return [_pointed_out("secret", 'right after "%s"' % match.group("name"))]
    for match in _LOGIN_PAIR.finditer(text):
        value = match.group("value").rstrip(".!?")
        if not value.isdigit() and _reads_as_value(value):
            return ['the name:password pair after "%s", whose second half reads as the password itself' % match.group("name")]
    return []


# --- a credential given as an argument on a command line ---------------------------------------
# A lesson from a failed command is where such a line comes from: the command that worked, as it was typed.
#   `./export --user app --password VALUE`, `npm publish --token VALUE`: the value after a space, as after `=`.
_OPTION_WORD = r"passw(?:or)?d|passwd|pass|pwd|passphrase|token|secret|api[-_]?key|access[-_]?key|secret[-_]?key|auth[-_]?token|client[-_]?secret"
_LONG_OPTION = re.compile(
    r"(?i)(?<![\w-])--(?P<name>(?!(?:no|ask|prompt|with|without|skip|show|hide|require|generate|random|stdin)[-_])"
    r"(?:[a-z0-9]+[-_])*?(?:" + _OPTION_WORD + r"))(?P<joined>[ \t]+|=)[\"'`]?(?P<value>[^\s\"'`]+)"
)
_ONLY_PASS = re.compile(r"(?i)(?:^|[-_])pass$")  # `--pass=VALUE`: the one name of these that the check after `=` does not know
_STARTS = r"(?<![\w.-])"
_SAME_COMMAND = r"(?![\w-])[^\n|;&]{0,200}?\s"
_VALUE = r"[\"'`]?(?P<value>[^\s\"'`]+)"
# `mysql -u root -pVALUE shop`: joined to -p. `-p` alone, or with a space after it, asks for the password and holds none.
_JOINED = re.compile(_STARTS + r"(?P<program>mysql|mysqldump|mysqladmin|mysqlimport|mysqlcheck|mariadb(?:-dump|-admin|-import|-check)?)" + _SAME_COMMAND + r"-p" + _VALUE)
# `docker login -u ci -p VALUE host`, `sshpass -p 'VALUE' ssh ...`, `redis-cli -a VALUE ping`.
_AFTER_A_LETTER = (
    ("-p", re.compile(
        _STARTS + r"(?P<program>(?:docker|podman|nerdctl|buildah)\s+login|helm\s+registry\s+login|sshpass|mongo(?:sh|dump|restore|export|import)?)"
        + _SAME_COMMAND + r"-p\s*" + _VALUE
    )),
    ("-a", re.compile(_STARTS + r"(?P<program>redis-cli)" + _SAME_COMMAND + r"-a\s+" + _VALUE)),
)
# `curl -u name:VALUE https://...`, `wget --user name:VALUE`, `http -a name:VALUE` (`-a` and `--auth` are httpie's).
_NAME_AND_VALUE = re.compile(
    _STARTS + r"(?P<program>curl|wget|xh|https?)(?=\s)" + _SAME_COMMAND
    + r"(?P<option>-u|-U|--user|--proxy-user|-a|--auth)(?:\s+|=|(?<=-[uU])(?=\S))[\"'`]?[^\s:\"'`=]+:(?P<value>[^\s\"'`]+)"
)
_HTTPIE = ("http", "https", "xh")
# "Log in to the admin panel with admin / VALUE": a name and a password with a slash between them.
_LOGIN_SLASH = re.compile(
    r"(?i)\b(?P<name>log[ -]?ins?|logons?|sign[ -]?ins?|credentials?|creds|accounts?|basic[ -]auth)\b"
    r"[^.!?\n]{0,60}?(?<![\w/.:@-])[A-Za-z0-9][\w.@+-]{1,39}\s+/\s+(?P<value>[^\s\"'`,;:/)]{4,})"
)
_ENDS_A_SENTENCE = ".,;:!?)"


def _as_after_equals(kind: str, value: str) -> bool:
    """Whether the word after `--password` or `--token` is taken for the value, by the measure used after `=`."""
    lower = value.lower()
    if not value or value.startswith("-") or _placeholder(value) or _a_file(value) or lower in _ORDINARY or lower in _AFTER_PASSWORD:
        return False  # another option, a pointer to the value, or the next word of a sentence
    if kind == "password":
        return len(value) >= 4
    digit = any(char.isdigit() for char in value)
    mixed = value != value.lower() and value != value.upper()
    return (digit and len(value) >= 4) or (mixed and len(value) >= 6) or len(value) >= 8


def _on_a_command_line(text: str) -> List[str]:
    for match in _LONG_OPTION.finditer(text):
        name = match.group("name")
        if match.group("joined") == "=" and not _ONLY_PASS.search(name):
            continue  # `--password=VALUE` and the like are found above, next to the name
        kind = "password" if _SAYS_PASSWORD.search(name) else "secret"
        if _as_after_equals(kind, match.group("value").rstrip(_ENDS_A_SENTENCE)):
            return [_pointed_out(kind, 'right after "--%s"' % name)]
    for match in _JOINED.finditer(text):
        value = match.group("value").rstrip(_ENDS_A_SENTENCE)
        if value and not _placeholder(value):
            return [_pointed_out("password", 'joined to "-p" of %s' % match.group("program"))]
    for letter, pattern in _AFTER_A_LETTER:
        for match in pattern.finditer(text):
            value = match.group("value").rstrip(_ENDS_A_SENTENCE)
            if not value.startswith("-") and _reads_as_value(value):
                return [_pointed_out("password", 'after "%s" of %s' % (letter, " ".join(match.group("program").split())))]
    for match in _NAME_AND_VALUE.finditer(text):
        value = match.group("value").rstrip(_ENDS_A_SENTENCE)
        option, program = match.group("option"), match.group("program")
        if option in ("-a", "--auth") and program not in _HTTPIE:
            continue
        if value and not _placeholder(value):
            return ['the name:password pair after "%s" of %s, whose second half reads as the password itself' % (option, program)]
    for match in _LOGIN_SLASH.finditer(text):
        value = match.group("value").rstrip(".!?")
        typed = any(char.isdigit() for char in value) or any(char in "!@#$%^&*+=?~" for char in value)
        if typed and not _A_NUMBER.match(value) and _reads_as_value(value):
            return ['the name / password pair after "%s", whose second half reads as the password itself' % match.group("name")]
    return []


def _random_looking(text: str) -> List[str]:
    for match in _TOKEN.finditer(text):
        for part in re.split(r"[_-]+", match.group(0)):
            if len(part) < 20 or part.isalpha() or part.isdigit():
                continue
            digits = sum(1 for char in part if char.isdigit())
            entropy = _entropy(part)
            if entropy >= 4.0 or (digits >= 3 and entropy >= 3.5):
                return ["a long random-looking string (a key or a token)"]
    for match in _BASE64.finditer(text):
        token = match.group(0)
        if any(char.isdigit() for char in token) and _entropy(token) >= 4.5:
            return ["a long random-looking string (a key or a token)"]
    return []


def _names_the_secret(name: str) -> bool:
    """DB_PASSWORD, authToken, STRIPE_KEY: a name whose value is the secret itself."""
    words = [word.lower() for word in _NAME_WORD.findall(name)]
    if not words or words[-1] in _ABOUT_A_SECRET:
        return False
    for index, word in enumerate(words):
        if word in ("key", "keys") and index and words[index - 1] in _PLAIN_KEYS:
            continue
        if word in _SECRET_WORDS or word.endswith(_SECRET_ENDINGS):
            return True
    return False


def _worth_guarding(name: str, value: str) -> bool:
    """Whether a value from an .env file is one the store must never repeat."""
    if len(value) < 4 or value.lower() in _HARMLESS:
        return False
    if value.startswith(("${", "$(", "<", "{{")) or re.match(r"^\$[A-Za-z_]\w*$", value):
        return False
    if _a_file(value):
        return False
    if _names_the_secret(name):
        return True  # DB_PASSWORD=hunter: short and plain, and still the password
    if value.isdigit() and len(value) < 8:
        return False
    if value.startswith("/"):
        return False
    if _SECRET_NAME.search(name):
        return not re.match(r"^[a-z]{1,7}$", value)
    if "://" in value and "@" not in value:
        return False
    digit = any(char.isdigit() for char in value)
    letter = any(char.isalpha() for char in value)
    if len(value) >= 8 and digit and letter:
        return True
    return len(value) >= 20 and not any(char.isspace() for char in value)


def _unquote(raw: str) -> str:
    if raw[:1] in ('"', "'"):
        end = raw.rfind(raw[0])
        if end > 0:
            return raw[1:end]
    return re.split(r"\s+#", raw, 1)[0].strip()


def parse_env(text: str) -> Iterator[Tuple[str, str]]:
    """(name, value) for each `NAME=value` line of an .env-style file."""
    for line in text.splitlines():
        match = _ENV_LINE.match(line)
        if match:
            yield match.group(1), _unquote(match.group(2))


def _is_env_file(name: str) -> bool:
    lower = name.lower()
    if lower.endswith(_NOT_REAL):
        return False
    return lower == ".env" or lower.startswith(".env.") or lower.endswith(".env") or lower in (".envrc", ".npmrc", ".pypirc")


def _env_files(root: str) -> Iterator[str]:
    count = 0
    for folder, folders, files in os.walk(root):
        depth = 0 if folder == root else os.path.relpath(folder, root).count(os.sep) + 1
        folders[:] = sorted(name for name in folders if name not in _SKIP_DIRS) if depth < _ENV_DEPTH else []
        for name in sorted(files):
            if _is_env_file(name):
                yield os.path.join(folder, name)
                count += 1
                if count >= _ENV_FILES_MOST:
                    return


def project_secrets(root: str, environ: Optional[dict] = None) -> List[Known]:
    """The values this project must not see repeated: from its .env files and the environment."""
    known = []  # type: List[Known]
    seen = set()
    for path in _env_files(root):
        try:
            if os.path.getsize(path) > _ENV_FILE_LIMIT:
                continue
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        where = os.path.relpath(path, root).replace(os.sep, "/")
        for name, value in parse_env(text):
            if value not in seen and _worth_guarding(name, value):
                seen.add(value)
                known.append((name, value, where))
    for name, value in sorted((os.environ if environ is None else environ).items()):
        if value not in seen and len(value) >= 12 and _SECRET_NAME.search(name) and _worth_guarding(name, value):
            seen.add(value)
            known.append((name, value, "the environment"))
    return known


def _repeats(text: str, value: str) -> bool:
    """Whether `text` holds `value`. A short plain word has to stand on its own: "hunter" is not found in "hunters"."""
    if len(value) >= 8 or not value.isalnum():
        return value in text
    return re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(value), text) is not None


def scan(text: str, known: Sequence[Known] = ()) -> List[str]:
    """The kinds of secret found in `text`. Empty when it is clean."""
    found = []  # type: List[str]
    for name, value, where in known:
        if _repeats(text, value):
            found.append("the value of %s from %s" % (name, where))
    found += [kind for kind, shape in _SHAPES if shape.search(text)]
    found += _assigned(text)
    found += _on_a_command_line(text)
    found += _random_looking(text)
    return found


def scan_all(texts: Iterable[str], known: Sequence[Known] = ()) -> List[str]:
    """scan() over several texts, each kind named once."""
    found = []  # type: List[str]
    for text in texts:
        for kind in scan(text, known):
            if kind not in found:
                found.append(kind)
    return found
