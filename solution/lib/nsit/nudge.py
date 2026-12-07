"""One line for Claude when the person's message reads like something to keep.

Plain pattern matching on the message: phrases such as "from now on", "always", "never",
"we agreed". No model is asked. When the message also holds what looks like a secret, the
line says not to store the value; when it names an earlier day, it says to record that day.
"""
import datetime
import re
from typing import Optional

from . import secretscan
from .session_start import SKILL

_DAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_MONTHS = "january|february|march|april|june|july|august|september|october|november|december"

_DECISION = re.compile(
    r"""(?ix)(?<![A-Za-z])(?:
        from\s+(?:now|here|today|this\s+point)\s+on(?:wards?)? | going\s+forward | moving\s+forward | henceforth
      | in\s+(?:the\s+)?future | as\s+of\s+(?:today|now) | until\s+further\s+notice | for\s+the\s+time\s+being
      | always | never | must
      | (?:we|i|they|you)(?:\s+have|\s+had|['’]ve|['’]d)?\s+(?:all\s+)?(?:agreed|decided)
      | (?:it|that)(?:\s+was|\s+is|\s+has\s+been|['’]s(?:\s+been)?)\s+(?:agreed|decided)
      | \w+\s+(?:has\s+|had\s+)?decided\s+(?:that|to|on|against|we)
      | (?:the|our|a)\s+(?:new\s+)?(?:decision|agreement|rule|policy|convention|guideline|standard)\s+(?:is|was|here)
      | (?:rule|decision|policy|convention|note\s+for\s+later)\s*:
      | as\s+a\s+rule | house\s+rule | team\s+rule
      | remember\s+(?:that|this|to|it) | remember\s*: | don['’]?t\s+forget | do\s+not\s+forget
      | (?:keep|bear)\s+(?:it\s+|this\s+|that\s+)?in\s+mind
      | for\s+(?:future\s+reference|the\s+record|next\s+time|later\s+sessions?) | next\s+time | every\s+time | each\s+time
      | we\s+(?:always|never|only|don['’]?t|do\s+not|no\s+longer|now|prefer|use|stopped|switched|moved)
      | (?:do\s+not|don['’]?t)\s+(?:ever|touch|use|run|commit|push|edit|change|modify|delete|add|put|write|import|call|install)
      | stop\s+(?:using|doing|adding|running|putting|writing|committing|asking) | no\s+more | not\s+any\s?more | no\s+longer
      | instead\s+of | rather\s+than
      | i\s+(?:already\s+|just\s+)?(?:told|said|asked|mentioned|explained) | (?:as|like)\s+i\s+said | how\s+many\s+times
      | that(?:['’]s|\s+is|\s+was)\s+(?:wrong|not\s+right|not\s+how|not\s+what|incorrect)
      | you\s+(?:should(?:n['’]?t)?|were\s+supposed\s+to)\s+(?:have|not)
      | leave\s+[^.!?\n]{1,60}?\s+alone | hands\s+off | off[\s-]limits | (?:is|are|stays?)\s+frozen | hold\s+off | on\s+hold
      | prefer(?:s|red)? | by\s+default | the\s+default\s+(?:is|should)
      | make\s+sure\s+(?:to|you|that|we)
    )(?![A-Za-z])"""
)
_EARLIER = re.compile(
    r"(?i)(?<![A-Za-z])(?:yesterday|last\s+(?:night|week|month|year|quarter|sprint|time|%s)"
    r"|(?:a|an|one|two|three|four|five|six|several|a\s+few|a\s+couple\s+of|\d+)\s+(?:days?|weeks?|months?|years?)\s+ago"
    r"|earlier\s+(?:today|this\s+(?:week|month|year))|this\s+morning|the\s+other\s+day|a\s+while\s+ago"
    r"|(?:back\s+)?in\s+(?:%s)|on\s+(?:%s)|\d{4}-\d{2}-\d{2})(?![A-Za-z])" % (_DAYS, _MONTHS, _DAYS)
)
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

RECORD = (
    "This message reads like a decision, a correction or a rule for later. If it is one, record it with the `" + SKILL + "` "
    "skill (`nsit add`; `nsit update`, `supersede` or `retire` for an entry it changes) before you end this turn."
)
NO_VALUE = " It also holds what looks like a secret (%s): never put that value in an entry; say where the value lives instead."
WHICH_DAY = " If it was decided on an earlier day, pass that day with `--when YYYY-MM-DD` and not today's date; today is %s %s."


def reads_like_a_decision(message: str) -> bool:
    return _DECISION.search(message) is not None


def line(message: str, root: str, env: dict, today: Optional[datetime.date] = None) -> Optional[str]:
    """The reminder for this message, or None when it does not read like something to keep."""
    if not reads_like_a_decision(message):
        return None
    text = RECORD
    kinds = secretscan.scan(message, secretscan.project_secrets(root, env))
    if kinds:
        text += NO_VALUE % "; ".join(kinds)
    if _EARLIER.search(message):
        day = today or datetime.date.today()
        text += WHICH_DAY % (_WEEKDAYS[day.weekday()], day.isoformat())
    return text
