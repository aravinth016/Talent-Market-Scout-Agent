from pydantic import BaseModel, ConfigDict

class JobPosting(BaseModel):
    model_config = ConfigDict(extra="ignore")
    posting_id: str
    title: str
    employer: str | None = None
    location: str | None = None
    posted_at: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    salary_is_estimated: bool = False
    salary_disclosed: bool = False
    description: str | None = None
    url: str | None = None
