"""One line for Claude when the person's message reads like something to keep.

Plain pattern matching on the message, no model is asked. The phrases are the ones that speak
about the project or about later: "from now on", "we agreed", "Marta decided", "remember that",
"I told you", "no longer", "we switched to", "that's our convention", "let's keep", "the team
wants". Words that are just as common in a plain request for the task at hand ("always", "never",
"must", "instead of", "rather than", "prefer", "by default", "next time") do not count on their
own: "The function should never return None" is a task, not a rule of the project.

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
    r"|designers?|design\s+team|security\s+team|legal\s+team|reviewers?|owner|founders?"
)

_DECISION = re.compile(
    r"""(?ix)(?<![A-Za-z])(?:
      # about later
        from\s+(?:now|here|today|this\s+point)\s+on(?:wards?)? | going\s+forward | moving\s+forward | henceforth
      | in\s+future | in\s+the\s+future\s*, | as\s+of\s+(?:today|now) | until\s+further\s+notice | for\s+the\s+time\s+being
      | for\s+(?:future\s+reference|the\s+record|next\s+time|(?:later|future)\s+sessions?)
      | remember\s+(?:that|this) | remember\s*[:,] | (?:keep|bear)\s+(?:it\s+|this\s+|that\s+)?in\s+mind
      | (?:rule|decision|policy|convention|note\s+for\s+later)\s*:
      # about the project: who decided, what the team does
      | (?:we|i|they|you)(?:\s+have|\s+had|['’]ve|['’]d)?\s+(?:all\s+|both\s+|just\s+|already\s+)?(?:agreed|decided)
      | (?:it|that)(?:\s+was|\s+is|\s+has\s+been|['’]s(?:\s+been)?)\s+(?:agreed|decided)
      | (?!not\b|never\b|be\b|yet\b)[A-Za-z][\w-]+,?\s+(?:has\s+|had\s+)?decided\s+(?:that|to|on|against|we)
      | (?:the|our|a)\s+(?:new\s+)?(?:decision|agreement|rule|policy|convention|guideline|standard)\s+(?:is|was|here)
      | our\s+(?:team\s+|house\s+|coding\s+|naming\s+|project\s+)?(?:convention|rule|policy|standard|practice|style\s+guide|house\s+style|agreement)s?
      | as\s+a\s+rule | house\s+rule | team\s+rule | (?:team|project|coding|naming)\s+convention
      | (?:the|our)\s+(?:whole\s+)?(?:""" + _PEOPLE + r""")\s+(?:wants?|wanted|decided|agreed|prefers?|asked|insists?|requires?|expects?|says?|said|told)
      | let['’]?s\s+(?:keep|stick\s+(?:to|with)|agree|always|never|make\s+it\s+a\s+rule|standardi[sz]e\s+on|settle\s+on)
      | (?P<we>we)(?:\s+now|\s+all|\s+still|\s+only)?\s+(?:
            always | never | use | prefer | stopped | switched | moved\s+to | migrated | standardi[sz]ed | no\s+longer
          | (?:don['’]?t|do\s+not)\s+(?:use|do|want|allow|commit|push|touch|run|write|put|add|edit|ship|deploy|merge|mock|support)
        )
      | no\s+longer
      | stop\s+(?:using|doing|adding|running|putting|writing|committing|asking|making|creating|touching)
      | (?:do\s+not|don['’]?t)\s+ever
      # a correction of how Claude works
      | i\s+(?:already\s+|just\s+)?told\s+you | i\s+already\s+(?:said|asked|mentioned|explained)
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

RECORD = (
    "This message may hold a decision, a correction or a rule for later sessions. If it does, record it with the `" + SKILL + "` "
    "skill (`nsit add`; `nsit update`, `supersede` or `retire` for an entry it changes) before you end this turn. "
    "A request about the task at hand only is not an entry: for that, record nothing."
)
NO_VALUE = " It also holds what looks like a secret (%s): never put that value in an entry; say where the value lives instead."
WHICH_DAY = " If it was decided on an earlier day, pass that day with `--when YYYY-MM-DD` and not today's date."
UNTIL_DAY = " If it holds until a day, pass that day alone, `--until YYYY-MM-DD`: the plugin then ends the entry by itself."
TODAY = " Today is %s %s."


def reads_like_a_decision(message: str) -> bool:
    for match in _DECISION.finditer(message):
        if match.group("we") and _ASKED.search(message[max(0, match.start() - 12):match.start()]):
            continue
        return True
    return False


def line(message: str, root: str, env: dict, today: Optional[datetime.date] = None) -> Optional[str]:
    """The reminder for this message, or None when it does not read like something to keep."""
    if not reads_like_a_decision(message):
        return None
    text = RECORD
    kinds = secretscan.scan(message, secretscan.project_secrets(root, env))
    if kinds:
        text += NO_VALUE % "; ".join(kinds)
    days = (WHICH_DAY if _EARLIER.search(message) else "") + (UNTIL_DAY if _LATER.search(message) else "")
    if days:
        day = today or datetime.date.today()
        text += days + TODAY % (WEEKDAYS[day.weekday()], day.isoformat())
    return text
