from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class URLAnalysisRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)


class EmailRegistration(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=7, max_length=128)
    confirm_password: str = Field(min_length=7, max_length=128)

    @model_validator(mode="after")
    def passwords_must_match(self):
        if self.password != self.confirm_password:
            raise ValueError("Password and Confirm Password must match")
        return self


class EmailLogin(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class PasswordResetRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)


class PasswordReset(BaseModel):
    token: str = Field(min_length=32, max_length=200)
    password: str = Field(min_length=12, max_length=128)


class GoogleCredential(BaseModel):
    credential: str = Field(min_length=32, max_length=8192)


class ProfileCompletion(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=2, max_length=80)
    profession_type: Literal["student", "working_professional"]
    age: int = Field(ge=13, le=120)
    college: str = Field(default="", max_length=160)
    course: str = Field(default="", max_length=120)
    job_title: str = Field(default="", max_length=120)
    company: str = Field(default="", max_length=160)


class InitialPasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class AnalysisResponse(BaseModel):
    id: str
    mode: Literal["url", "screenshot", "hybrid"]
    status: Literal["completed", "partial", "unavailable"]
    label: str | None = None
    risk_score: float | None = None
    url_result: dict | None = None
    screenshot_result: dict | None = None
    factors: list[str] = []
    model_versions: dict = {}
    created_at: datetime


class DatasetImport(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    dataset_type: Literal["url", "screenshot", "hybrid"]
    url_column: str | None = None
    label_column: str = Field(min_length=1, max_length=100)
    phishing_label: str = Field(min_length=1, max_length=100)
    legitimate_label: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)


class URLTrainingRequest(BaseModel):
    dataset_id: str = Field(min_length=1, max_length=80)
    n_estimators: int = Field(default=300, ge=50, le=2000)
    max_depth: int = Field(default=6, ge=2, le=14)
    learning_rate: float = Field(default=0.05, gt=0, le=0.5)
    random_seed: int = Field(default=42, ge=0, le=2_147_483_647)


class FeedbackSubmission(BaseModel):
    rating: int = Field(ge=1, le=5)
    experience: str = Field(min_length=10, max_length=1000)
    reported_url: str | None = Field(default=None, max_length=2048)


class FeedbackModeration(BaseModel):
    status: Literal["approved", "rejected"]
