from typing import Literal

from fastapi import APIRouter, Query, Request, Response

from app.schemas import EvalRunDetail, EvalRunRequest, EvalRunSummary
from app.security.guard import ApiError

router = APIRouter(prefix="/eval")


@router.post("/run", response_model=EvalRunDetail)
def run_eval(request: Request, body: EvalRunRequest):
    state = request.app.state
    state.guard.check_rate(request, "eval")
    if not body.modes or len(set(body.modes)) != len(body.modes):
        raise ApiError(400, "INVALID_REQUEST", "Select one or more distinct retrieval modes.")
    runner = state.eval_runner
    if runner is None:
        from app.eval.runner import EvalRunner

        runner = EvalRunner(state.retriever, storage=state.storage)
    try:
        result = runner.run(body)
    except ValueError:
        raise ApiError(400, "INVALID_REQUEST", "Invalid evaluation parameters.") from None
    if state.storage.get_eval_run(result.summary.run_id) is None:
        state.storage.save_eval_run(result.summary, result.case_results)
    return result


@router.get("/runs", response_model=list[EvalRunSummary])
def list_runs(request: Request, limit: int = Query(50, ge=1)):
    return request.app.state.storage.list_eval_runs(limit)


@router.get("/runs/{run_id}", response_model=EvalRunDetail)
def get_run(request: Request, run_id: str):
    result = request.app.state.storage.get_eval_run(run_id)
    if result is None:
        raise ApiError(404, "NOT_FOUND", "Evaluation run not found.")
    return result


@router.get("/runs/{run_id}/report")
def get_report(request: Request, run_id: str, format: Literal["md", "html"] = "md"):
    result = get_run(request, run_id)
    from app.eval.report import render_report

    content = render_report(result, format)
    media_type = "text/html" if format == "html" else "text/markdown"
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="eval-report.{format}"'},
    )
