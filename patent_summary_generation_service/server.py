from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from summary_generator import generate_summary

app = FastAPI(title="Patent Summary Generation API")


class GenerateRequest(BaseModel):
    idea: str
    test_mode: bool = False


class GenerateResponse(BaseModel):
    summary: str


@app.post("/generate-summary", response_model=GenerateResponse)
def generate(req: GenerateRequest):
    if not req.idea.strip():
        raise HTTPException(status_code=400, detail="idea must not be empty")
    summary = generate_summary(req.idea, test_mode=req.test_mode)
    return GenerateResponse(summary=summary)
