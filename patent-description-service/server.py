from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from description_generator import generate_description

app = FastAPI(title="Patent Description Generation API")


class GenerateRequest(BaseModel):
    summary: str
    test_mode: bool = False


class GenerateResponse(BaseModel):
    description: str


@app.post("/generate-description", response_model=GenerateResponse)
def generate(req: GenerateRequest):
    if not req.summary.strip():
        raise HTTPException(status_code=400, detail="summary must not be empty")
    description = generate_description(req.summary, test_mode=req.test_mode)
    return GenerateResponse(description=description)
