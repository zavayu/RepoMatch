"""Serve the existing recommender to the web frontend."""

from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import Annotated, Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, StringConstraints
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from repomatch.auth import init_db, require_user, router
from repomatch.recommender import RepoMatch, load_repositories
from repomatch.skills import extract_skills, normalize_skill


@asynccontextmanager
async def lifespan(app):
    project_root = Path(__file__).resolve().parents[2]
    load_dotenv(project_root / ".env")

    # Build the index once, rather than once per search
    default_dataset = project_root / "data/repositories.jsonl"
    dataset = Path(os.environ.get("REPOMATCH_DATASET", default_dataset))
    app.state.matcher = RepoMatch(load_repositories(dataset))
    init_db()
    yield


app = FastAPI(title="RepoMatch", lifespan=lifespan)
app.include_router(router)


@app.post("/api/me/resume/skills", dependencies=[Depends(require_user)])
def resume_skills(
    resume: Annotated[UploadFile, File()],
    skills: Annotated[list[str] | None, Form(max_length=50)] = None,
):
    if resume.size is not None and resume.size > 5 * 1024 * 1024:
        raise HTTPException(413, "Choose a PDF that is 5 MB or smaller.")
    if resume.file.read(5) != b"%PDF-":
        raise HTTPException(415, "Choose a PDF résumé.")
    resume.file.seek(0)

    try:
        reader = PdfReader(resume.file)
        if reader.is_encrypted:
            raise HTTPException(422, "Choose a PDF without password protection.")
        if len(reader.pages) > 10:
            raise HTTPException(422, "Choose a PDF with 10 pages or fewer.")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PyPdfError, ValueError, RecursionError):
        raise HTTPException(422, "Could not read this PDF. Try exporting a new copy.") from None

    if not text.strip():
        raise HTTPException(422, "This PDF has no selectable text. Try a text-based PDF.")

    existing = {normalize_skill(skill) for skill in skills or ()}
    return {"skills": [skill for skill in extract_skills(text) if normalize_skill(skill) not in existing]}


class SearchRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    skills: list[Annotated[str, Field(max_length=100)]] = Field(default_factory=list, max_length=50)
    mode: Literal["personalized", "keywords"] = "personalized"


@app.get("/api/status")
def status():
    return {"repository_count": len(app.state.matcher.repos)}


@app.post("/api/search")
def search(request: SearchRequest):
    # Rank once so the frontend can page through a stable set of matches
    repository_count = len(app.state.matcher.repos)
    results = app.state.matcher.recommend(
        request.query,
        request.skills,
        top_n=repository_count,
        candidates=repository_count,
        bm25_only=request.mode == "keywords",
    )
    # Do not present zero-signal padding as a match
    results = [result for result in results if result["reasons"]]
    return {
        "results": results,
        "repository_count": len(app.state.matcher.repos),
        "query": request.query,
        "mode": request.mode,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
