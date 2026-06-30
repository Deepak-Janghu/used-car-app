# main.py — Used Car app backed by a SQLite database (via SQLModel)

import os
from contextlib import asynccontextmanager   # used to run code when the app starts
from pathlib import Path                      # build file paths that work anywhere
from enum import Enum                          # fixed list of allowed choices

from fastapi import FastAPI, HTTPException, Depends    # Depends = "give this function what it asks for"
from fastapi.responses import FileResponse             # send the HTML file to the browser
from sqlmodel import SQLModel, Field, Session, create_engine, select
# SQLModel = base class; Field = validation/column rules; Session = one DB conversation;
# create_engine = connect to the DB; select = build a "SELECT" query.

# ----- 1) Where this file lives, so we can find static/index.html -----
BASE_DIR = Path(__file__).resolve().parent

# ----- 2) Connect to the database -----
# No DATABASE_URL set (your laptop) -> use a SQLite file named cars.db.
# Later, on Render, you can set DATABASE_URL to a Postgres URL and this same
# code switches to it with no other change.
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///cars.db")

# SQLite + FastAPI needs this one flag (FastAPI may use several threads). Other DBs don't.
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

# The "engine" is the object that actually talks to the database.
# echo=True prints every SQL command to your terminal so you can SEE what SQLModel does.
engine = create_engine(DATABASE_URL, echo=True, connect_args=connect_args)

# ----- 3) Allowed choices for two fields -----
class FuelType(str, Enum):
    petrol = "Petrol"
    diesel = "Diesel"
    cng = "CNG"
    electric = "Electric"
    hybrid = "Hybrid"

class Transmission(str, Enum):
    manual = "Manual"
    automatic = "Automatic"

# ----- 4) The models -----
# Shared fields + validation rules. "..." isn't needed here; SQLModel treats
# a field with no default as required.
class CarBase(SQLModel):
    make: str = Field(min_length=1)
    model: str = Field(min_length=1)
    year: int = Field(ge=1990, le=2026)
    price: int = Field(gt=0)
    mileage_km: int = Field(ge=0)
    fuel_type: FuelType
    transmission: Transmission
    owners: int = Field(default=1, ge=1, le=10)
    city: str = Field(min_length=1)

# The real database table (table=True). Adds the auto-numbered id column.
class Car(CarBase, table=True):
    id: int | None = Field(default=None, primary_key=True)

# What the user sends when adding a car (no id yet).
class CarCreate(CarBase):
    pass

# What we return (includes the id).
class CarPublic(CarBase):
    id: int

# For edits: every field optional, so you can change just one.
class CarUpdate(SQLModel):
    make: str | None = None
    model: str | None = None
    year: int | None = None
    price: int | None = None
    mileage_km: int | None = None
    fuel_type: FuelType | None = None
    transmission: Transmission | None = None
    owners: int | None = None
    city: str | None = None

# ----- 5) Create the database file + tables when the app starts -----
def create_db_and_tables():
    SQLModel.metadata.create_all(engine)   # makes cars.db and the cars table if missing

@asynccontextmanager
async def lifespan(app: FastAPI):
    # everything before "yield" runs once at startup
    create_db_and_tables()
    yield
    # everything after "yield" runs at shutdown (nothing needed for now)

app = FastAPI(title="Used Car API", lifespan=lifespan)

# ----- 6) A session = one short conversation with the database -----
# FastAPI calls this for each request (via Depends), then closes it automatically.
def get_session():
    with Session(engine) as session:
        yield session

# ----- 7) Serve the web page -----
@app.get("/")
def home():
    return FileResponse(BASE_DIR / "static" / "index.html")

# ----- 8) The API, now reading/writing the real database -----

# CREATE
@app.post("/cars", response_model=CarPublic, status_code=201)
def create_car(car: CarCreate, session: Session = Depends(get_session)):
    db_car = Car.model_validate(car)   # turn the validated input into a table row
    session.add(db_car)                # stage the new row
    session.commit()                   # write it to cars.db
    session.refresh(db_car)            # reload so we get the database-assigned id
    return db_car

# READ ALL
@app.get("/cars", response_model=list[CarPublic])
def list_cars(session: Session = Depends(get_session)):
    return session.exec(select(Car)).all()   # SELECT * FROM car

# READ ONE
@app.get("/cars/{car_id}", response_model=CarPublic)
def get_car(car_id: int, session: Session = Depends(get_session)):
    car = session.get(Car, car_id)     # fetch by primary key
    if not car:
        raise HTTPException(status_code=404, detail="Car not found")
    return car

# UPDATE (change any subset of fields)
@app.put("/cars/{car_id}", response_model=CarPublic)
def update_car(car_id: int, car: CarUpdate, session: Session = Depends(get_session)):
    db_car = session.get(Car, car_id)
    if not db_car:
        raise HTTPException(status_code=404, detail="Car not found")
    new_data = car.model_dump(exclude_unset=True)   # only fields the user actually sent
    for key, value in new_data.items():
        setattr(db_car, key, value)                 # apply each change
    session.add(db_car)
    session.commit()
    session.refresh(db_car)
    return db_car

# DELETE
@app.delete("/cars/{car_id}")
def delete_car(car_id: int, session: Session = Depends(get_session)):
    car = session.get(Car, car_id)
    if not car:
        raise HTTPException(status_code=404, detail="Car not found")
    session.delete(car)
    session.commit()
    return {"message": f"Car {car_id} deleted"}