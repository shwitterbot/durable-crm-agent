from contextlib import asynccontextmanager
from importlib.resources import files
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from openai import OpenAIError

from . import auth, db, state
from .extraction import extractor
from .models import Approval, Message


def create_app(model=None):
    @asynccontextmanager
    async def lifespan(app):
        db.initialize()
        app.state.extractor = model or extractor()
        yield
        app.state.extractor.close()

    app = FastAPI(title="Durable CRM Intake", lifespan=lifespan)

    @app.exception_handler(state.Conflict)
    def conflict(request, error):
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @app.exception_handler(state.Missing)
    def missing(request, error):
        return JSONResponse(status_code=404, content={"detail": str(error)})

    @app.exception_handler(OpenAIError)
    @app.exception_handler(psycopg.Error)
    def unavailable(request, error):
        return JSONResponse(
            status_code=503, content={"detail": "Backend unavailable. Retry with the same ID."}
        )

    @app.get("/", response_class=HTMLResponse)
    def home():
        return files("app").joinpath("index.html").read_text()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/sessions", dependencies=[Depends(auth.customer)], status_code=201)
    def create_session():
        return state.new_session()

    @app.get("/sessions/{identity}", dependencies=[Depends(auth.customer)])
    def get_session(identity: UUID):
        return state.session(identity)

    @app.post("/sessions/{identity}/messages", dependencies=[Depends(auth.customer)])
    def message(identity: UUID, body: Message):
        try:
            return state.submit(identity, body, app.state.extractor)
        except ValueError as error:
            if isinstance(error, state.Conflict):
                raise
            raise HTTPException(502, "Could not extract valid fields; no action was submitted") from error

    @app.post("/sessions/{identity}/approval", dependencies=[Depends(auth.operator)])
    def approval(identity: UUID, body: Approval):
        return state.approve(identity, body.approved)

    return app


app = create_app()
