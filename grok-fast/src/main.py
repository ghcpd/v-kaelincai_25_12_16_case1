from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, validator
from datetime import datetime
import uuid

app = FastAPI()

class BookAppointmentRequest(BaseModel):
    user_id: str = Field(min_length=1)
    service_type: str = Field(enum=["consultation", "followup", "emergency"])
    datetime: str
    duration_minutes: int = Field(ge=1, le=480)
    notes: str = Field(default="", max_length=500)

    @validator('datetime')
    def validate_datetime(cls, v):
        try:
            datetime.fromisoformat(v.replace('Z', '+00:00'))
        except ValueError:
            raise ValueError('Invalid datetime format')
        return v

class AppointmentResponse(BaseModel):
    id: str
    status: str
    message: str

appointments = {}

@app.post("/api/v2/appointments/book", response_model=AppointmentResponse)
def book_appointment(request: BookAppointmentRequest):
    apt_id = str(uuid.uuid4())
    appointments[apt_id] = {
        "user_id": request.user_id,
        "service_type": request.service_type,
        "datetime": request.datetime,
        "duration_minutes": request.duration_minutes,
        "notes": request.notes,
        "status": "confirmed"
    }
    return AppointmentResponse(id=apt_id, status="confirmed", message="Appointment booked successfully")

@app.get("/api/v2/appointments/{apt_id}", response_model=AppointmentResponse)
def get_appointment(apt_id: str):
    if apt_id not in appointments:
        raise HTTPException(status_code=404, detail="Appointment not found")
    apt = appointments[apt_id]
    return AppointmentResponse(id=apt_id, status=apt["status"], message="Appointment details")

@app.post("/api/v2/appointments/{apt_id}/cancel", response_model=AppointmentResponse)
def cancel_appointment(apt_id: str):
    if apt_id not in appointments:
        raise HTTPException(status_code=404, detail="Appointment not found")
    appointments[apt_id]["status"] = "cancelled"
    return AppointmentResponse(id=apt_id, status="cancelled", message="Appointment cancelled")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)