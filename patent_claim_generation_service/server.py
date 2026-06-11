from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from claim_generator import generate_claims, PatentSearchUnavailable

app = FastAPI(title="Patent Claim Generation API")


class GenerateRequest(BaseModel):
    summary: str
    description: str
    test_mode: bool = False
    minimal: bool = False


class ClaimMatchOut(BaseModel):
    matching_claim: str
    score: float
    patent_number: str


class ClaimEntry(BaseModel):
    text: str
    matches: list[ClaimMatchOut]


class GenerateResponse(BaseModel):
    claims: dict[str, ClaimEntry]


@app.post("/generate-claims", response_model=GenerateResponse)
def generate(req: GenerateRequest):
    if not req.summary.strip():
        raise HTTPException(status_code=400, detail="summary must not be empty")
    if not req.description.strip():
        raise HTTPException(status_code=400, detail="description must not be empty")
    try:
        result = generate_claims(
            req.summary, req.description, test_mode=req.test_mode, minimal=req.minimal
        )
    except PatentSearchUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return GenerateResponse(**result)
