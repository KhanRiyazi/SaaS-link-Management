# main.py - Affiliate Link Management API
# A comprehensive web application for managing and tracking affiliate marketing links

# ==================== IMPORTS ====================
from fastapi import FastAPI, HTTPException, Depends, Query, status, Request, UploadFile, File, Form
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.responses import RedirectResponse, JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, HttpUrl, Field
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
from sqlalchemy import create_engine, Column, String, Integer, DateTime, Boolean, Float, Text, ForeignKey, func, desc
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session, relationship
from passlib.context import CryptContext
import secrets
import string
from uuid import uuid4
import json
import uvicorn
import os
from pathlib import Path

# ==================== INITIALIZE FASTAPI ====================
app = FastAPI(
    title="Affiliate Link Management API",
    description="API for managing links and affiliate marketing links with tracking",
    version="1.0.0"
)

# ==================== DIRECTORY SETUP ====================
STATIC_DIR = Path("static")
TEMPLATES_DIR = Path("templates")
UPLOAD_DIR = Path("uploads")

STATIC_DIR.mkdir(exist_ok=True)
TEMPLATES_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(exist_ok=True)

(STATIC_DIR / "css").mkdir(exist_ok=True)
(STATIC_DIR / "js").mkdir(exist_ok=True)
(STATIC_DIR / "images").mkdir(exist_ok=True)

# ==================== STATIC FILE MOUNTING ====================
app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# ==================== TEMPLATE SETUP ====================
templates = Jinja2Templates(directory="templates")

# ==================== SECURITY SETUP ====================
security = HTTPBearer()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# ==================== DATABASE SETUP ====================
DATABASE_URL = "sqlite:///./links.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# ==================== CACHE SETUP ====================
class SimpleCache:
    def __init__(self):
        self.cache = {}
    
    def get(self, key):
        return self.cache.get(key)
    
    def setex(self, key, time, value):
        self.cache[key] = value
    
    def delete(self, key):
        if key in self.cache:
            del self.cache[key]

redis_client = SimpleCache()

# ==================== DATABASE MODELS ====================
class User(Base):
    __tablename__ = "users"
    
    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid4()))
    email = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=True)
    hashed_password = Column(String, nullable=False)
    api_key = Column(String, unique=True, index=True, default=lambda: secrets.token_urlsafe(32))
    avatar = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    is_admin = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)
    
    links = relationship("Link", back_populates="owner", cascade="all, delete-orphan")

class Link(Base):
    __tablename__ = "links"
    
    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid4()))
    slug = Column(String, unique=True, index=True, nullable=False)
    original_url = Column(String, nullable=False)
    title = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    thumbnail = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    is_featured = Column(Boolean, default=False)
    clicks = Column(Integer, default=0)
    user_id = Column(String, ForeignKey("users.id"))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    expires_at = Column(DateTime, nullable=True)
    password_hash = Column(String, nullable=True)
    
    owner = relationship("User", back_populates="links")
    affiliate_links = relationship("AffiliateLink", back_populates="link", cascade="all, delete-orphan")
    clicks_data = relationship("Click", back_populates="link", cascade="all, delete-orphan")

class AffiliateLink(Base):
    __tablename__ = "affiliate_links"
    
    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid4()))
    link_id = Column(String, ForeignKey("links.id"))
    affiliate_network = Column(String, nullable=False)
    commission_rate = Column(Float, nullable=True)
    referral_code = Column(String, nullable=True)
    custom_parameters = Column(Text, nullable=True)
    total_earnings = Column(Float, default=0.0)
    total_clicks = Column(Integer, default=0)
    total_conversions = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    link = relationship("Link", back_populates="affiliate_links")
    conversions = relationship("Conversion", back_populates="affiliate_link", cascade="all, delete-orphan")

class Click(Base):
    __tablename__ = "clicks"
    
    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid4()))
    link_id = Column(String, ForeignKey("links.id"))
    ip_address = Column(String)
    user_agent = Column(String)
    referrer = Column(String, nullable=True)
    country = Column(String, nullable=True)
    city = Column(String, nullable=True)
    device_type = Column(String, nullable=True)
    browser = Column(String, nullable=True)
    os = Column(String, nullable=True)
    clicked_at = Column(DateTime, default=datetime.utcnow)
    converted = Column(Boolean, default=False)
    conversion_amount = Column(Float, default=0.0)
    
    link = relationship("Link", back_populates="clicks_data")

class Conversion(Base):
    __tablename__ = "conversions"
    
    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid4()))
    affiliate_link_id = Column(String, ForeignKey("affiliate_links.id"))
    click_id = Column(String, ForeignKey("clicks.id"))
    amount = Column(Float, nullable=False)
    currency = Column(String, default="USD")
    order_id = Column(String, nullable=True)
    customer_email = Column(String, nullable=True)
    status = Column(String, default="completed")
    converted_at = Column(DateTime, default=datetime.utcnow)
    
    affiliate_link = relationship("AffiliateLink", back_populates="conversions")
    click = relationship("Click")

# Create tables
Base.metadata.create_all(bind=engine)

# ==================== PYDANTIC SCHEMAS ====================
class UserCreate(BaseModel):
    email: str
    full_name: Optional[str] = None
    password: str = Field(..., min_length=8)

class LinkCreate(BaseModel):
    original_url: HttpUrl
    slug: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    expires_at: Optional[datetime] = None

# ==================== HELPER FUNCTIONS ====================
def serialize_link(link: Link) -> Dict[str, Any]:
    """Convert SQLAlchemy Link object to JSON serializable dictionary"""
    return {
        'id': link.id,
        'slug': link.slug,
        'original_url': link.original_url,
        'title': link.title,
        'description': link.description,
        'thumbnail': link.thumbnail,
        'is_active': link.is_active,
        'is_featured': link.is_featured,
        'clicks': link.clicks,
        'user_id': link.user_id,
        'created_at': link.created_at.isoformat() if link.created_at else None,
        'updated_at': link.updated_at.isoformat() if link.updated_at else None,
        'expires_at': link.expires_at.isoformat() if link.expires_at else None,
    }

def serialize_affiliate_link(aff_link: AffiliateLink) -> Dict[str, Any]:
    """Convert SQLAlchemy AffiliateLink object to JSON serializable dictionary"""
    return {
        'id': aff_link.id,
        'link_id': aff_link.link_id,
        'link_slug': aff_link.link.slug if aff_link.link else None,
        'link_title': aff_link.link.title if aff_link.link else None,
        'affiliate_network': aff_link.affiliate_network,
        'commission_rate': aff_link.commission_rate,
        'referral_code': aff_link.referral_code,
        'custom_parameters': aff_link.custom_parameters,
        'total_earnings': float(aff_link.total_earnings),
        'total_clicks': aff_link.total_clicks,
        'total_conversions': aff_link.total_conversions,
        'created_at': aff_link.created_at.isoformat() if aff_link.created_at else None,
    }

def serialize_click(click: Click) -> Dict[str, Any]:
    """Convert SQLAlchemy Click object to JSON serializable dictionary"""
    return {
        'id': click.id,
        'link_id': click.link_id,
        'ip_address': click.ip_address,
        'user_agent': click.user_agent,
        'referrer': click.referrer,
        'country': click.country,
        'city': click.city,
        'device_type': click.device_type,
        'browser': click.browser,
        'os': click.os,
        'clicked_at': click.clicked_at.isoformat() if click.clicked_at else None,
        'converted': click.converted,
        'conversion_amount': float(click.conversion_amount),
    }

# ==================== DEPENDENCIES ====================
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

async def get_current_user_from_cookie(request: Request, db: Session = Depends(get_db)):
    api_key = request.cookies.get("api_key")
    if not api_key:
        return None
    user = db.query(User).filter(User.api_key == api_key, User.is_active == True).first()
    return user

def generate_unique_slug(db: Session, desired_slug: Optional[str] = None) -> str:
    if desired_slug:
        if not db.query(Link).filter(Link.slug == desired_slug).first():
            return desired_slug
    
    alphabet = string.ascii_letters + string.digits
    while True:
        slug = ''.join(secrets.choice(alphabet) for _ in range(6))
        if not db.query(Link).filter(Link.slug == slug).first():
            return slug

# ==================== WEB ROUTES ====================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request, db: Session = Depends(get_db)):
    current_user = await get_current_user_from_cookie(request, db)
    
    recent_links = db.query(Link).filter(
        Link.is_active == True,
        Link.is_featured == True
    ).order_by(desc(Link.created_at)).limit(6).all()
    
    # Serialize recent links for template
    recent_links_serialized = [serialize_link(link) for link in recent_links]
    
    stats = {
        "total_links": db.query(Link).count(),
        "total_clicks": db.query(Click).count(),
        "total_conversions": db.query(Conversion).count(),
        "total_earnings": db.query(func.sum(Conversion.amount)).scalar() or 0
    }
    
    return templates.TemplateResponse("index.html", {
        "request": request,
        "user": current_user,
        "recent_links": recent_links_serialized,
        "stats": stats
    })

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.post("/login")
async def login(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == email).first()
    if not user or not pwd_context.verify(password, user.hashed_password):
        return templates.TemplateResponse("login.html", {
            "request": request,
            "error": "Invalid email or password"
        })
    
    user.last_login = datetime.utcnow()
    db.commit()
    
    response = RedirectResponse(url="/dashboard", status_code=303)
    response.set_cookie(key="api_key", value=user.api_key, httponly=True, max_age=30*24*60*60)
    return response

@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})

@app.post("/register")
async def register(
    request: Request,
    email: str = Form(...),
    full_name: str = Form(None),
    password: str = Form(...),
    confirm_password: str = Form(...),
    db: Session = Depends(get_db)
):
    if password != confirm_password:
        return templates.TemplateResponse("register.html", {
            "request": request,
            "error": "Passwords do not match"
        })
    
    existing_user = db.query(User).filter(User.email == email).first()
    if existing_user:
        return templates.TemplateResponse("register.html", {
            "request": request,
            "error": "Email already registered"
        })
    
    hashed_password = pwd_context.hash(password)
    user = User(email=email, full_name=full_name, hashed_password=hashed_password)
    db.add(user)
    db.commit()
    
    response = RedirectResponse(url="/login", status_code=303)
    return response

@app.get("/logout")
async def logout():
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie("api_key")
    return response

@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(get_current_user_from_cookie),
    db: Session = Depends(get_db)
):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    links = db.query(Link).filter(Link.user_id == current_user.id).all()
    link_ids = [link.id for link in links]
    
    start_date = datetime.utcnow() - timedelta(days=days)
    
    total_links = len(links)
    total_clicks = db.query(Click).filter(Click.link_id.in_(link_ids)).count()
    
    conversions = db.query(Conversion).join(AffiliateLink).filter(
        AffiliateLink.link_id.in_(link_ids),
        Conversion.converted_at >= start_date
    ).all()
    total_conversions = len(conversions)
    total_earnings = sum(c.amount for c in conversions)
    
    click_growth = []
    for i in range(min(days, 30)):
        date = start_date + timedelta(days=i)
        count = db.query(Click).filter(
            Click.link_id.in_(link_ids),
            func.date(Click.clicked_at) == date.date()
        ).count()
        click_growth.append({"date": date.strftime("%Y-%m-%d"), "clicks": count})
    
    top_links = db.query(Link).filter(Link.user_id == current_user.id).order_by(desc(Link.clicks)).limit(5).all()
    top_links_serialized = [serialize_link(link) for link in top_links]
    
    recent_clicks = db.query(Click).filter(Click.link_id.in_(link_ids)).order_by(desc(Click.clicked_at)).limit(10).all()
    recent_clicks_serialized = [serialize_click(click) for click in recent_clicks]
    
    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "user": current_user,
        "stats": {
            "total_links": total_links,
            "total_clicks": total_clicks,
            "total_conversions": total_conversions,
            "total_earnings": total_earnings,
            "conversion_rate": round((total_conversions / total_clicks * 100) if total_clicks > 0 else 0, 2)
        },
        "click_growth": click_growth,
        "top_links": top_links_serialized,
        "recent_clicks": recent_clicks_serialized,
        "days": min(days, 30)
    })

@app.get("/links", response_class=HTMLResponse)
async def links_page(
    request: Request,
    page: int = Query(1, ge=1),
    search: str = Query(""),
    current_user: User = Depends(get_current_user_from_cookie),
    db: Session = Depends(get_db)
):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    per_page = 20
    offset = (page - 1) * per_page
    
    query = db.query(Link).filter(Link.user_id == current_user.id)
    
    if search:
        query = query.filter(Link.title.contains(search) | Link.original_url.contains(search))
    
    total = query.count()
    links = query.order_by(desc(Link.created_at)).offset(offset).limit(per_page).all()
    
    # Serialize links for JSON
    links_serialized = [serialize_link(link) for link in links]
    
    return templates.TemplateResponse("links.html", {
        "request": request,
        "user": current_user,
        "links": links_serialized,
        "page": page,
        "total_pages": (total + per_page - 1) // per_page,
        "search": search
    })

@app.get("/links/create", response_class=HTMLResponse)
async def create_link_page(request: Request, current_user: User = Depends(get_current_user_from_cookie)):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    return templates.TemplateResponse("create_link.html", {
        "request": request,
        "user": current_user
    })

@app.post("/links/create")
async def create_link(
    request: Request,
    original_url: str = Form(...),
    slug: str = Form(None),
    title: str = Form(None),
    description: str = Form(None),
    current_user: User = Depends(get_current_user_from_cookie),
    db: Session = Depends(get_db)
):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    if not original_url.startswith(('http://', 'https://')):
        original_url = 'https://' + original_url
    
    if not slug:
        slug = generate_unique_slug(db)
    else:
        existing = db.query(Link).filter(Link.slug == slug).first()
        if existing:
            return templates.TemplateResponse("create_link.html", {
                "request": request,
                "user": current_user,
                "error": "Slug already taken",
                "original_url": original_url,
                "slug": slug,
                "title": title
            })
    
    link = Link(
        slug=slug,
        original_url=original_url,
        title=title,
        description=description,
        user_id=current_user.id
    )
    
    db.add(link)
    db.commit()
    
    redis_client.setex(f"link:{slug}", 3600, original_url)
    
    return RedirectResponse(url="/links", status_code=303)

@app.get("/links/{link_id}/edit", response_class=HTMLResponse)
async def edit_link_page(
    request: Request,
    link_id: str,
    current_user: User = Depends(get_current_user_from_cookie),
    db: Session = Depends(get_db)
):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    link = db.query(Link).filter(Link.id == link_id, Link.user_id == current_user.id).first()
    if not link:
        return RedirectResponse(url="/links", status_code=303)
    
    return templates.TemplateResponse("edit_link.html", {
        "request": request,
        "user": current_user,
        "link": link
    })

@app.post("/links/{link_id}/edit")
async def update_link(
    request: Request,
    link_id: str,
    original_url: str = Form(...),
    slug: str = Form(None),
    title: str = Form(None),
    description: str = Form(None),
    is_active: bool = Form(True),
    current_user: User = Depends(get_current_user_from_cookie),
    db: Session = Depends(get_db)
):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    link = db.query(Link).filter(Link.id == link_id, Link.user_id == current_user.id).first()
    if not link:
        return RedirectResponse(url="/links", status_code=303)
    
    if not original_url.startswith(('http://', 'https://')):
        original_url = 'https://' + original_url
    
    if slug and slug != link.slug:
        existing = db.query(Link).filter(Link.slug == slug).first()
        if existing:
            return templates.TemplateResponse("edit_link.html", {
                "request": request,
                "user": current_user,
                "link": link,
                "error": "Slug already taken"
            })
        old_slug = link.slug
        link.slug = slug
        redis_client.delete(f"link:{old_slug}")
    
    link.original_url = original_url
    link.title = title
    link.description = description
    link.is_active = is_active
    link.updated_at = datetime.utcnow()
    
    db.commit()
    
    redis_client.setex(f"link:{link.slug}", 3600, link.original_url)
    
    return RedirectResponse(url="/links", status_code=303)

@app.post("/links/{link_id}/delete")
async def delete_link(
    link_id: str,
    current_user: User = Depends(get_current_user_from_cookie),
    db: Session = Depends(get_db)
):
    if not current_user:
        return JSONResponse({"error": "Unauthorized"}, status_code=401)
    
    link = db.query(Link).filter(Link.id == link_id, Link.user_id == current_user.id).first()
    if not link:
        return JSONResponse({"error": "Link not found"}, status_code=404)
    
    redis_client.delete(f"link:{link.slug}")
    db.delete(link)
    db.commit()
    
    return JSONResponse({"success": True})

@app.get("/affiliate", response_class=HTMLResponse)
async def affiliate_links_page(
    request: Request,
    current_user: User = Depends(get_current_user_from_cookie),
    db: Session = Depends(get_db)
):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    affiliate_links = db.query(AffiliateLink).join(Link).filter(Link.user_id == current_user.id).all()
    affiliate_links_serialized = [serialize_affiliate_link(aff_link) for aff_link in affiliate_links]
    
    # Get all user's links for the dropdown
    user_links = db.query(Link).filter(Link.user_id == current_user.id).all()
    user_links_serialized = [serialize_link(link) for link in user_links]
    
    return templates.TemplateResponse("affiliate_links.html", {
        "request": request,
        "user": current_user,
        "affiliate_links": affiliate_links_serialized,
        "links": user_links_serialized
    })

@app.get("/analytics", response_class=HTMLResponse)
async def analytics_page(
    request: Request,
    link_id: str = Query(""),
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(get_current_user_from_cookie),
    db: Session = Depends(get_db)
):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    links = db.query(Link).filter(Link.user_id == current_user.id).all()
    links_serialized = [serialize_link(link) for link in links]
    
    selected_link = None
    analytics_data = None
    
    if link_id:
        selected_link = db.query(Link).filter(Link.id == link_id, Link.user_id == current_user.id).first()
        if selected_link:
            start_date = datetime.utcnow() - timedelta(days=days)
            
            clicks = db.query(Click).filter(Click.link_id == link_id, Click.clicked_at >= start_date).all()
            
            from collections import defaultdict
            clicks_by_day = defaultdict(int)
            for click in clicks:
                day = click.clicked_at.strftime("%Y-%m-%d")
                clicks_by_day[day] += 1
            
            referrers = defaultdict(int)
            for click in clicks:
                if click.referrer:
                    referrers[click.referrer] += 1
            
            devices = {"mobile": 0, "desktop": 0, "tablet": 0}
            for click in clicks:
                if click.device_type:
                    devices[click.device_type] += 1
            
            analytics_data = {
                "total_clicks": len(clicks),
                "unique_clicks": len(set(c.ip_address for c in clicks)),
                "clicks_by_day": [{"date": date, "clicks": count} for date, count in sorted(clicks_by_day.items())],
                "top_referrers": [{"referrer": ref, "count": count, "percentage": round((count / len(clicks) * 100), 1) if clicks else 0} 
                                 for ref, count in sorted(referrers.items(), key=lambda x: x[1], reverse=True)[:10]],
                "devices": devices,
                "recent_clicks": [serialize_click(click) for click in clicks[:20]]
            }
    
    return templates.TemplateResponse("analytics.html", {
        "request": request,
        "user": current_user,
        "links": links_serialized,
        "selected_link": selected_link,
        "analytics": analytics_data,
        "days": days
    })

# ==================== REDIRECT ENDPOINT ====================

@app.get("/{slug}")
async def redirect_to_link(
    slug: str,
    request: Request,
    db: Session = Depends(get_db)
):
    cached_url = redis_client.get(f"link:{slug}")
    
    if cached_url:
        original_url = cached_url
        link = db.query(Link).filter(Link.slug == slug).first()
    else:
        link = db.query(Link).filter(Link.slug == slug).first()
        if not link:
            return templates.TemplateResponse("404.html", {"request": request}, status_code=404)
        original_url = link.original_url
        
        if link.expires_at and link.expires_at < datetime.utcnow():
            return templates.TemplateResponse("expired.html", {"request": request, "link": link}, status_code=410)
        
        if not link.is_active:
            return templates.TemplateResponse("inactive.html", {"request": request, "link": link}, status_code=403)
    
    client_ip = request.client.host
    user_agent = request.headers.get("user-agent", "")
    referrer = request.headers.get("referer", "")
    
    device_type = "desktop"
    if "mobile" in user_agent.lower():
        device_type = "mobile"
    elif "tablet" in user_agent.lower():
        device_type = "tablet"
    
    browser = "Other"
    if "Chrome" in user_agent:
        browser = "Chrome"
    elif "Firefox" in user_agent:
        browser = "Firefox"
    elif "Safari" in user_agent:
        browser = "Safari"
    elif "Edge" in user_agent:
        browser = "Edge"
    
    click = Click(
        link_id=link.id if link else None,
        ip_address=client_ip,
        user_agent=user_agent,
        referrer=referrer,
        device_type=device_type,
        browser=browser
    )
    
    db.add(click)
    
    if link:
        link.clicks += 1
        db.add(link)
    
    db.commit()
    
    return RedirectResponse(url=original_url, status_code=302)

# ==================== HEALTH CHECK ====================

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "database": "connected",
        "version": "1.0.0"
    }
    
    # ... (all your existing imports and code up to Base.metadata.create_all)

# Create tables
Base.metadata.create_all(bind=engine)

# ==================== DATABASE MIGRATION HELPER ====================
from sqlalchemy import inspect, text

def ensure_columns_exist():
    """Ensure all required columns exist in the database (for schema evolution)"""
    inspector = inspect(engine)
    
    # Check and fix affiliate_links table
    if 'affiliate_links' in inspector.get_table_names():
        columns = [col['name'] for col in inspector.get_columns('affiliate_links')]
        
        # Add created_at if missing
        if 'created_at' not in columns:
            print("🔧 Adding created_at column to affiliate_links table...")
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE affiliate_links ADD COLUMN created_at DATETIME DEFAULT CURRENT_TIMESTAMP"))
                conn.commit()
            print("✅ created_at column added successfully!")

# Run migration check
ensure_columns_exist()

# ... (rest of your code remains the same)

# ==================== FAVICON ====================

@app.get("/favicon.ico")
async def favicon():
    from fastapi.responses import Response
    return Response(content="", media_type="image/x-icon")

# ==================== RUN THE APP ====================

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)