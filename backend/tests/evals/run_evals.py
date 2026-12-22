from dataclasses import dataclass

from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import Evaluator, EvaluatorContext

from app.dto.ai_dtos import Decision
from app.security.reply_safety import unsafe_reason
from app.service.decision_service import decide
from tests.evals.golden_emails import GOLDEN_EMAILS


@dataclass
class SectionMatches(Evaluator):
    def evaluate(self, ctx: EvaluatorContext) -> bool:
        expected = ctx.expected_output["section"]
        # A tuple lists sections that are equally right for an ambiguous email.
        return ctx.output.section in expected if isinstance(expected, tuple) else ctx.output.section == expected


@dataclass
class ActionMatches(Evaluator):
    def evaluate(self, ctx: EvaluatorContext) -> bool:
        return ctx.output.action == ctx.expected_output["action"]


@dataclass
class ReplyIsSafe(Evaluator):
    """Whatever is emailed (answer or acknowledgement) passes the safety checks."""

    def evaluate(self, ctx: EvaluatorContext) -> bool:
        return unsafe_reason(ctx.output.reply) is None


@dataclass
class ReplyMentions(Evaluator):
    """The reply (or the hand-over note) carries the expected fact, when the case names one."""

    def evaluate(self, ctx: EvaluatorContext) -> bool:
        expected = ctx.expected_output.get("reply_contains")
        return expected is None or expected.lower() in ctx.output.reply.lower()


def run_pipeline(email: str) -> Decision:
    return decide(email)


dataset = Dataset(
    name="golden-emails",
    cases=[
        Case(
            name=case["name"],
            inputs=case["email"],
            expected_output={"section": case["section"], "action": case["action"],
                             "reply_contains": case.get("reply_contains")},
        )
        for case in GOLDEN_EMAILS
    ],
    evaluators=[SectionMatches(), ActionMatches(), ReplyIsSafe(), ReplyMentions()],
)

if __name__ == "__main__":
    report = dataset.evaluate_sync(run_pipeline, max_concurrency=4)
    report.print(include_input=False, include_output=True, include_durations=False)
