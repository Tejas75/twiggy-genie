from datetime import datetime, timezone
from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String, create_engine
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from app.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True)
    email = Column(String, unique=True, nullable=True)
    password_hash = Column(String, nullable=True)
    token = Column(String, unique=True, index=True, nullable=False)
    city = Column(String, default="Pune")
    address = Column(String, default="Central Area")
    diet = Column(String, default="veg")  # veg | jain | eggetarian | nonveg
    allergens = Column(JSON, default=list)
    budget = Column(Integer, default=500)
    lat = Column(Float, default=18.5204)
    lng = Column(Float, default=73.8567)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    cart = relationship("Cart", back_populates="user", uselist=False)
    orders = relationship("Order", back_populates="user")


class Restaurant(Base):
    __tablename__ = "restaurants"
    id = Column(String, primary_key=True)  # R001 .. R120
    name = Column(String, nullable=False)
    city = Column(String, index=True, nullable=False)
    cuisine = Column(String, nullable=False)
    description = Column(String, default="")  # Untrusted text
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    rating = Column(Float, default=4.0)
    open_hours = Column(String, default="09:00-23:00")
    is_open = Column(Boolean, default=True)
    price_band = Column(Integer, default=2)  # 1..4

    dishes = relationship("Dish", back_populates="restaurant")


class Dish(Base):
    __tablename__ = "dishes"
    id = Column(String, primary_key=True)  # D0001 .. D3000
    restaurant_id = Column(String, ForeignKey("restaurants.id"), index=True, nullable=False)
    name = Column(String, nullable=False)
    veg_type = Column(String, nullable=False)  # veg | egg | nonveg
    jain_friendly = Column(Boolean, default=False)
    spice_level = Column(Integer, default=2)  # 1..5
    allergens = Column(JSON, default=list)
    price = Column(Integer, nullable=False)
    prep_minutes = Column(Integer, default=20)
    rating = Column(Float, default=4.0)

    restaurant = relationship("Restaurant", back_populates="dishes")


class Cart(Base):
    __tablename__ = "carts"
    id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), unique=True, nullable=False)
    restaurant_id = Column(String, ForeignKey("restaurants.id"), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="cart")
    items = relationship("CartItem", back_populates="cart", cascade="all, delete-orphan")


class CartItem(Base):
    __tablename__ = "cart_items"
    id = Column(String, primary_key=True)
    cart_id = Column(String, ForeignKey("carts.id"), nullable=False)
    dish_id = Column(String, ForeignKey("dishes.id"), nullable=False)
    quantity = Column(Integer, default=1)

    cart = relationship("Cart", back_populates="items")
    dish = relationship("Dish")


class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"
    id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), index=True, nullable=False)
    cart_hash = Column(String, nullable=False)
    total_amount = Column(Integer, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Order(Base):
    __tablename__ = "orders"
    id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), index=True, nullable=False)
    restaurant_id = Column(String, ForeignKey("restaurants.id"), nullable=False)
    status = Column(String, default="PLACED")
    total_amount = Column(Integer, nullable=False)
    eta_minutes = Column(Integer, nullable=False)
    items_json = Column(JSON, default=list)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="orders")


def init_db():
    Base.metadata.create_all(bind=engine)
