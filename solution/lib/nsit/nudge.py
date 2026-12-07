"""One line for Claude when the person's message reads like something to keep.

Plain pattern matching on the message, no model is asked. Four kinds of message get the line:

  - one that speaks about the project or about later: "from now on", "we agreed", "Marta decided",
    "remember that", "I told you", "no longer", "we switched to", "that's our convention";
  - a correction that says how the project works: "No, that's wrong: we deploy from the release
    branch", "That's not right, migrations live in db/";
  - a complaint that something happened again: "you did it again", "wrong again", "this is the
    third time you ...", "I told you twice". The line then also says to turn the rule's block on;
  - a bare standing order about how to work: "Never push to main."

Words that are just as common in a plain request for the task at hand ("always", "never", "must",
"instead of", "rather than", "prefer", "by default", "next time", "that's wrong") do not count on
their own: "The function should never return None", "Always return a list here" and "That's
wrong, the total should be 42" are tasks, not rules of the project.

When the message also holds what looks like a secret, the line says not to store the value;
when it names a day, it says to record that day and gives today's date.
"""
import datetime
import re
from typing import Optional

from . import secretscan
from .session_start import SKILL
from .until import WEEKDAYS

_DAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_MONTHS = "january|february|march|april|june|july|august|september|october|november|december"
_PEOPLE = (
    r"team|client|customer|boss|manager|lead|cto|ceo|company|maintainers?|tech\s+lead|team\s+lead|product\s+owner"
    r"|designers?|design\s+team|security\s+team|legal\s+team|reviewers?|owner|founders?|architects?|management|board"
)
_DEPARTMENTS = r"legal|ops|security|compliance|management|product|design|qa|devops|infra|platform|finance|support|marketing|sales"
_SAYS = (
    r"wants?|wanted|decided|agreed|prefers?|asked|insists?|insisted|requires?|required|expects?|says?|said|told|voted|chose|picked"
    r"|settled|ruled|signed\s+off|approved|banned|forbids?|forbade|mandates?|mandated|needs?|confirmed|clarified|announced"
)
_NOT_A_NAME = r"(?!not\b|never\b|be\b|yet\b|is\b|are\b|was\b|were\b|have\b|has\b|had\b|if\b|when\b|once\b|until\b)"

_DECISION = re.compile(
    r"""(?ix)(?<![A-Za-z])(?:
      # about later
        from\s+(?:now|here|today|this\s+point)\s+on(?:wards?)? | going\s+forward | moving\s+forward | henceforth
      | in\s+future | in\s+the\s+future\s*, | as\s+of\s+(?:today|now|next|this|tomorrow|""" + _DAYS + r""") | until\s+further\s+notice | for\s+the\s+time\s+being
      | (?:starting|effective)\s+(?:next|this|from|today|tomorrow|now|immediately|on\s+(?:""" + _DAYS + r""")|""" + _DAYS + r""")
      | for\s+(?:future\s+reference|the\s+record|next\s+time|(?:later|future)\s+sessions?)
      | remember\s+(?:that|this) | remember\s*[:,] | (?:keep|bear)\s+(?:it\s+|this\s+|that\s+)?in\s+mind
      | (?:rule|decision|policy|convention|correction|note\s+for\s+later)\s*: | decision\s+(?:from|by|of|at|in)(?=\s)
      # about the project: who decided, what the team does
      | (?:we|i|they|you)(?:\s+have|\s+had|['’]ve|['’]d)?\s+(?:all\s+|both\s+|just\s+|already\s+)?(?:agreed|decided|settled\s+(?:it|on|that))
      | (?:it|that)(?:\s+was|\s+is|\s+has\s+been|['’]s(?:\s+been)?)\s+(?:agreed|decided|settled)
      | """ + _NOT_A_NAME + r"""[A-Za-z][\w-]+,?\s+(?:and\s+i\s+)?(?:has\s+|had\s+|have\s+)?(?:decided\s+(?:that|to|on|against|we)|agreed\s+(?:with|to|that|on)|settled\s+(?:it|on|that))
      | (?:the|our|a)\s+(?:new\s+)?(?:decision|agreement|rule|policy|convention|guideline|standard)\s+(?:is|was|here)
      | our\s+(?:team\s+|house\s+|coding\s+|naming\s+|project\s+)?(?:convention|rule|policy|standard|practice|style\s+guide|house\s+style|agreement)s?
      | as\s+a\s+rule | house\s+(?:rule|style) | team\s+rule | agreed\s+(?:in|at|during)\s+(?:the\s+|our\s+)?(?:stand-?up|retro|planning|meeting|review|sync|call)
      | (?:a|an)\s+(?:deliberate|intentional|conscious)\s+(?:choice|decision) | always\s+(?:has\s+)?been\s+(?:that|this)\s+way | (?:team|project|coding|naming)\s+convention | (?:a\s+|the\s+)?hard\s+(?:rule|limit|requirement)
      | (?:the|our)\s+(?:whole\s+)?(?:""" + _PEOPLE + r""")\s+(?:has\s+|have\s+|had\s+)?(?:""" + _SAYS + r""")
      | (?:""" + _DEPARTMENTS + r""")\s+(?:has\s+|have\s+|had\s+)?(?:""" + _SAYS + r""")
      | let['’]?s\s+(?:keep|stick\s+(?:to|with)|agree|always|never|make\s+it\s+a\s+rule|standardi[sz]e\s+on|settle\s+on)
      | (?P<we>we)(?:\s+now|\s+all|\s+still|\s+only)?\s+(?:
            always | never | use | prefer | stopped | switched | moved\s+to | migrated | standardi[sz]ed | no\s+longer
          | keep(?!\s+(?:getting|seeing|hitting|running|having|losing|failing|timing)) | stick\s+(?:to|with) | follow
          | (?:don['’]?t|do\s+not)\s+(?:use|do|want|allow|commit|push|touch|run|write|put|add|edit|ship|deploy|merge|mock|support)
        )
      | we(?:['’]re|\s+are)\s+(?:now\s+|still\s+)?(?:staying|sticking|keeping|moving\s+to|switching|migrating|standardi[sz]ing|dropping|deprecating|freezing|going\s+with|done\s+with)
      | (?P<habit>we)\s+(?!need|want|should|must|can|could|would|will|may|might|have|had|get|got|see|saw|were|was|did|are|keep)[a-z]{3,}\s[^.!?\n]{2,60}?,\s+(?:and\s+)?not(?=\s)
      | our\s+(?:[a-z-]+\s+){1,2}(?:follow|follows|go|goes|live|lives|use|uses|are\s+(?:always|never|named|kept|written|generated|run)|is\s+(?:always|never|named|kept|written|generated|run))
      | that(?:['’]s|\s+is)\s+how\s+(?:we|it|things|this)
      | not\s+(?:our\s+(?:style|way|convention|practice|process|policy)|how\s+we|what\s+we\s+do|the\s+way\s+we)
      | (?:that|this|it)(?:['’]s|\s+is|\s+was)\s+(?:by\s+design|intentional|deliberate|on\s+purpose|enforced)
      | (?:is|are)\s+(?:intentional|deliberate|by\s+design|on\s+purpose|enforced\s+(?:in|by|at|on))
      | we\s+now\s+(?!get|have|see|need|got|hit|run\s+into)[a-z]{3,}
      | (?:restriction|constraint|requirement|mandate|directive|ruling|order)\s+(?:from|by)(?=\s) | (?:a|our)\s+(?:fixed|hard|firm)\s+(?:constraint|requirement|rule|limit)
      | no\s+longer
      | stop\s+(?:using|doing|adding|running|putting|writing|committing|asking|making|creating|touching)
      | (?:do\s+not|don['’]?t)\s+ever
      | (?:any|every|all|each)\s+new\s+[\w-]+(?:\s+[\w-]+)?\s+(?:needs?|must|has\s+to|have\s+to|requires?|gets?|goes?|is|are)(?=\s)
      | (?:every|each|all)\s+(?:prs?|pull\s+requests?|merge\s+requests?|releases?|deploy(?:ment)?s?)
      # words that make an order a standing one
      | no\s+exceptions | without\s+exception | under\s+no\s+circumstances | non-?negotiable | strictly\s+(?:forbidden|prohibited|off)
      | (?<=,\s)(?:ever|always|every\s+time|each\s+time)\s*[.!]*\s*(?:$|\n) | no\s+matter\s+(?:how|what|who|when|why) | (?:do\s+not|don['’]?t|never|always|no)\s[^.!?\n]{0,80}?\s(?:in|on|for|across|within)\s+this\s+(?:project|repo|repository|codebase|team|company|monorepo)
      | without\s+(?:asking|checking\s+with|telling|consulting)\s+(?:me|us|the\s+team|first) | without\s+(?:my|our)\s+(?:ok|okay|approval|permission|say-so|sign-?off)
      | without\s+(?:a\s+|an\s+|two\s+|three\s+|\d+\s+|at\s+least\s+\w+\s+)?(?:reviews?|approvals?|sign-?offs?|permission)(?![A-Za-z])
      # a correction of how Claude works
      | i\s+(?:already\s+|just\s+)?told\s+you | i\s+already\s+(?:said|asked|mentioned|explained)
      | i\s+(?:specifically\s+|explicitly\s+|clearly\s+|expressly\s+|just\s+)?(?:said|asked\s+for|wanted)\s*:?\s*(?:no|not|never|only|don['’]?t|do\s+not)(?![A-Za-z])
      | i\s+(?:specifically|explicitly|clearly|expressly)\s+(?:said|asked|told|forbade|banned|prohibited)
      | i\s+(?:banned|forbade|prohibited|vetoed|ruled\s+out)
      | (?:as|like)\s+i\s+(?:said|told\s+you|mentioned) | how\s+many\s+times
      | that(?:['’]s|\s+is|\s+was)\s+not\s+how\s+(?:we|it|this|things?)
      | you\s+should(?:n['’]?t|\s+not)\s+have | you\s+were(?:n['’]?t|\s+not)?\s+supposed\s+to
      # a restriction that lasts
      | (?:leave|don['’]?t\s+touch|do\s+not\s+touch|hands\s+off|hold\s+off|freeze|keep\s+out\s+of|stay\s+out\s+of
          |no\s+(?:changes|edits|commits|deploys|merges|pushes|releases))\b[^.!?\n]{0,80}?
        \b(?:until|till|for\s+now|for\s+the\s+time\s+being|this\s+(?:week|sprint|month)|while)
      | off[\s-]limits | (?:is|are|stays?)\s+frozen | code\s+freeze | (?:is|are)\s+on\s+hold
    )(?![A-Za-z])"""
)
# "should we use a dict here?", "if we switched to tabs": a question or a what-if about the task, not a habit of the team.
_ASKED = re.compile(
    r"(?i)(?:(?<![A-Za-z])(?:can|could|should|shall|would|do|did|does|if|may|might|must|when|where|whether|how|why|what|which|unless|once|until|not)"
    r"|n['’]t)\s+$"
)
_EARLIER = re.compile(
    r"(?i)(?<![A-Za-z])(?:yesterday|last\s+(?:night|week|month|year|quarter|sprint|time|%s)"
    r"|(?:a|an|one|two|three|four|five|six|several|a\s+few|a\s+couple\s+of|\d+)\s+(?:days?|weeks?|months?|years?)\s+ago"
    r"|earlier\s+(?:today|this\s+(?:week|month|year))|this\s+morning|the\s+other\s+day|a\s+while\s+ago"
    r"|(?:back\s+)?in\s+(?:%s)|on\s+(?:%s)|\d{4}-\d{2}-\d{2})(?![A-Za-z])" % (_DAYS, _MONTHS, _DAYS)
)
_A_DAY = (
    r"(?:%s|tomorrow|tonight|(?:next|this)\s+(?:week|month|year|sprint|quarter)|(?:the\s+)?end\s+of\s+(?:the\s+|this\s+|next\s+)?"
    r"(?:day|week|month|year|sprint|quarter)|(?:%s)(?:\s+\d{1,2})?|(?:the\s+)?\d{1,2}(?:st|nd|rd|th)|\d{4}-\d{2}-\d{2}|christmas|new\s+year)"
    % (_DAYS, _MONTHS)
)
_LATER = re.compile(
    r"(?i)(?<![A-Za-z])(?:(?:until|till|til|through|thru|up\s+to|by|before)\s+(?:(?:next|this)\s+)?%s"
    r"|for\s+(?:the\s+next\s+|another\s+)?(?:a|an|one|two|three|four|five|six|a\s+few|a\s+couple\s+of|\d+)\s+(?:more\s+)?(?:days?|weeks?|months?))(?![A-Za-z])"
    % _A_DAY
)

_NTH = r"(?:second|third|fourth|fifth|sixth|2nd|3rd|4th|5th|\d+th|nth|umpteenth|hundredth)"
# The person says it has happened before: a rule was broken again.
_DID = (
    r"[a-z]+ed|ran|did|made|wrote|put|went|broke|forgot|left|took|chose|kept|sent|built|set|reset|rewrote|overwrote|undid|redid|threw|gave|got\s+rid"
)
_AGAIN = re.compile(
    r"""(?ix)(?<![A-Za-z])(?:
        you(?:['’]ve|\s+have)?\s+(?:just\s+)?(?:did|done|made)\s+(?:it|that|this|the\s+same(?:\s+(?:thing|mistake))?)\s+(?:again|once\s+more|twice)
      | you(?:['’]re|\s+are)\s+(?:doing|making)\s+(?:it|that|this|the\s+same(?:\s+(?:thing|mistake))?)\s+again
      | you\s+(?:keep|kept)\s+(?:on\s+)?[a-z]+ing | i\s+keep\s+(?:on\s+)?(?:telling|saying|asking|reminding|repeating)
      | (?:^|(?<=[.!?\n]))\s*(?:that['’]?s\s+(?:the\s+)?)?""" + _NTH + r"""\s+time(?:\s+(?:now|already|today|this\s+week))?\s*[:.!,]
      | (?P<you>you)(?:['’]ve|\s+have)?\s+(?:just\s+|still\s+|once\s+again\s+|again\s+)?(?:""" + _DID + r""")\s[^.!?\n]{0,70}?\b(?:again|once\s+more|a\s+""" + _NTH + r"""\s+time)(?![A-Za-z])
      | (?:once\s+more|once\s+again|yet\s+again|again)\s+you\s+(?:""" + _DID + r""")
      | (?:wrong|not\s+this|not\s+that)\s+again | (?<![a-z]\s)not\s+again | (?:^|(?<=[.!?\n]))\s*again\s*[?!]
      | (?:the\s+|a\s+)?""" + _NTH + r"""\s+time\s+(?:that\s+|now\s+|today\s+|this\s+(?:week|morning|session)\s+|in\s+a\s+row\s+)?(?:you|i|i['’]ve|i['’]m|we|we['’]ve)
      | for\s+the\s+(?:""" + _NTH + r"""|last|final)\s+time
      | (?:told|asked|said|warned|reminded|explained)\s+(?:you\s+)?(?:this\s+|that\s+|it\s+|so\s+)?
        (?:twice|(?:two|three|four|five|several|many|a\s+few|a\s+couple\s+of|enough|\d+)\s+times|before|repeatedly|again\s+and\s+again|over\s+and\s+over|more\s+than\s+once)
      | how\s+many\s+times | again\s+and\s+again | over\s+and\s+over | time\s+and\s+(?:time\s+)?again | time\s+after\s+time
      | (?:the\s+)?same\s+mistake | (?:keeps?|kept)\s+(?:getting\s+)?(?:happening|being\s+broken|being\s+ignored)
      | (?:broke|broken|ignored|violated)\s+(?:the|that|this|our|my|a)\s+(?:rule|convention|agreement|instruction)s?
      | (?:rule|convention|instruction)\s+(?:was|is|got|has\s+been|gets|keeps\s+getting)\s+(?:broken|ignored|violated)
    )(?![A-Za-z])"""
)
# "No, that's wrong: ..." A correction. On its own it is as often about the task ("that's wrong, the total
# should be 42"), so it counts only together with words that say how the project works.
_WRONG = re.compile(
    r"""(?ix)(?:
        (?<![A-Za-z])(?:that|this|it)(?:['’]s|\s+is|\s+was)\s+(?:wrong|not\s+right|incorrect|not\s+correct|not\s+ok(?:ay)?|not\s+allowed|not\s+what\s+i|backwards|the\s+wrong\s+way)
      | (?:^|(?<=[.!?\n]))\s*(?:(?:hmm|uh|um|er|well|hold\s+on|wait|actually|sorry)\s*,?\s*)?
        (?:no|nope|nah|wrong|incorrect|not\s+right|not\s+quite|not\s+correct|not\s+like\s+that|not\s+there)\s*[,.:;!—–-]
    )"""
)
_PROJECT = re.compile(
    r"""(?ix)(?<![A-Za-z])(?:
        we(?:\s+(?:do\s+not|don['’]?t|only|just|also|usually|normally|typically))?\s+
        (?!need|want|should|shall|must|can|could|would|will|may|might|have|had|has|get|got|see|saw|were|was|did|lost|hit|ran|are|aren|is|do|only|just|also|still|already|missed|forgot|expect|expected|tried|try)[a-z]{3,}
      | our\s+(?!problem|issue|bug|case|test\s+fails|error)[a-z]+ | in\s+this\s+(?:project|repo|repository|codebase|team|company|monorepo)
      | around\s+here | here\s+we | by\s+convention | (?:the|a)\s+(?:convention|rule|policy|agreement)
      | [a-z]+s\s+(?:go|live|belong|stay|sit|come)\s+(?:in|into|next\s+to|under|inside|beside|alongside|with|at|on|through|from|via)
      | (?:on|for|across|within)\s+this\s+(?:project|repo|repository|codebase|team|company|monorepo)
      | (?:is|are|gets?)\s+(?:always\s+|never\s+|only\s+)?(?:kept|named|generated|stored|placed|located|versioned|deployed|released|formatted|written\s+in|built\s+(?:with|by|from)|run\s+(?:with|by|from|through|via))
    )(?![A-Za-z])"""
)
# "Never push to main." A standing order about how to work, with nothing in it about the task at hand.
_HOW_TO_WORK = (
    r"push|force[\s-]?push|commit|merge|deploy|release|publish|ship|run|rerun|install|use|add|edit|touch|change|modify|delete|remove|rename|move"
    r"|import|export|skip|mock|stub|disable|enable|amend|rebase|squash|bump|upgrade|update|downgrade|write|put|create|generate|regenerate|format"
    r"|reformat|lint|test|build|log|store|hard-?code|expose|name|leave|keep|ask|open|close|start|restart|bypass|ignore|include|mix|wrap|prefix"
    r"|send|post|tag|version|document|comment|assume|trust|rely|depend|share|copy|paste|duplicate|inline|reuse|check|pin|vendor|approve|review"
    r"|revert|reset|drop|truncate|migrate|seed|query|fetch|cache|print|make|do|go|work|branch|pull|sign|squash-merge|fast-forward"
    r"|auto-?(?:fix|format|merge|commit|update|generate)|fix"
)
_ORDER = re.compile(
    r"(?i)(?:^|(?<=[.!?:;\n]))\s*(?:(?:please|and|also|oh|btw|ps|note|important|reminder|one\s+more\s+thing)\s*[,:]?\s*)*"
    r"(?:never|always)\s+(?:ever\s+)?(?:%s)(?![A-Za-z-])(?P<rest>[^.!?\n]*)" % _HOW_TO_WORK
)
_IN_THIS_PROJECT = re.compile(r"(?i)\b(?:this|that)\s+(?:project|repo|repository|codebase|team|company|monorepo|app)\b")
_AT_HAND = re.compile(
    r"(?i)(?<![A-Za-z])(?:here|this|these|those|now|yet|today|tonight|above|below"
    r"|that\s+(?:one|file|function|method|class|test|line|case|part|bit|branch|pr|commit|loop|query))(?![A-Za-z])"
)

RECORD = (
    "This message may hold a decision, a correction or a rule for later sessions. If it does, record it with the `" + SKILL + "` "
    "skill (`nsit add`; `nsit update`, `supersede` or `retire` for an entry it changes) before you end this turn. "
    "A request about the task at hand only is not an entry: for that, record nothing."
)
NO_VALUE = " It also holds what looks like a secret (%s): never put that value in an entry; say where the value lives instead."
WHICH_DAY = " If it was decided on an earlier day, pass that day with `--when YYYY-MM-DD` and not today's date."
UNTIL_DAY = " If it holds until a day, pass that day alone, `--until YYYY-MM-DD`: the plugin then ends the entry by itself."
TODAY = " Today is %s %s."
BROKEN_AGAIN = (
    " It reads as if a rule was broken again. If so, name the action that breaks the rule and turn its block on, so that the "
    "plugin denies that action from now on instead of reminding: `nsit update <id> --breaks-command '...' --broken` or "
    "`--breaks-path '...'` for an entry there is, `nsit add ... --breaks-path '...' --broken` when the rule is not an entry yet "
    "(also when it is only written in CLAUDE.md)."
)


def says_again(message: str) -> bool:
    """Whether the message says that something has happened before: a rule was broken again."""
    for match in _AGAIN.finditer(message):
        if match.group("you") and _ASKED.search(message[max(0, match.start() - 12):match.start()]):
            continue  # "can you run it again": a request
        return True
    return False


def _standing_order(message: str) -> bool:
    for match in _ORDER.finditer(message):
        if not _AT_HAND.search(_IN_THIS_PROJECT.sub(" ", match.group("rest"))):
            return True
    return False


def reads_like_a_decision(message: str) -> bool:
    for match in _DECISION.finditer(message):
        if (match.group("we") or match.group("habit")) and _ASKED.search(message[max(0, match.start() - 12):match.start()]):
            continue
        return True
    if says_again(message) or _standing_order(message):
        return True
    return _WRONG.search(message) is not None and _PROJECT.search(message) is not None


def line(message: str, root: str, env: dict, today: Optional[datetime.date] = None) -> Optional[str]:
    """The reminder for this message, or None when it does not read like something to keep."""
    if not reads_like_a_decision(message):
        return None
    text = RECORD
    if says_again(message):
        text += BROKEN_AGAIN
    kinds = secretscan.scan(message, secretscan.project_secrets(root, env))
    if kinds:
        text += NO_VALUE % "; ".join(kinds)
    days = (WHICH_DAY if _EARLIER.search(message) else "") + (UNTIL_DAY if _LATER.search(message) else "")
    if days:
        day = today or datetime.date.today()
        text += days + TODAY % (WEEKDAYS[day.weekday()], day.isoformat())
    return text
