from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl
from sqlalchemy.orm import Session
from typing import Optional
import random
import string

from database import SessionLocal, URL, Click

# Create app FIRST
app = FastAPI(title="URL Shortener API")

# Add CORS IMMEDIATELY after creating app
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods including OPTIONS
    allow_headers=["*"],  # Allows all headers
)

# Database dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Request models
class URLRequest(BaseModel):
    url: HttpUrl
    custom_code: Optional[str] = None

# Helper functions
def generate_short_code(length=6):
    characters = string.ascii_letters + string.digits
    return ''.join(random.choices(characters, k=length))

def is_valid_custom_code(code: str) -> bool:
    if len(code) < 3 or len(code) > 20:
        return False
    return code.isalnum()

# ==================== ENDPOINTS ====================

@app.get("/")
def home():
    return {
        "message": "URL Shortener API",
        "docs": "Visit /docs for API documentation"
    }

@app.post("/shorten")
def shorten_url(request: URLRequest, db: Session = Depends(get_db)):
    if request.custom_code:
        if not is_valid_custom_code(request.custom_code):
            raise HTTPException(
                status_code=400, 
                detail="Custom code must be 3-20 alphanumeric characters"
            )
        
        existing = db.query(URL).filter(URL.short_code == request.custom_code).first()
        if existing:
            raise HTTPException(
                status_code=400, 
                detail=f"Code '{request.custom_code}' is already taken"
            )
        
        short_code = request.custom_code
    else:
        short_code = generate_short_code()
        while db.query(URL).filter(URL.short_code == short_code).first():
            short_code = generate_short_code()
    
    db_url = URL(
        short_code=short_code,
        original_url=str(request.url)
    )
    
    db.add(db_url)
    db.commit()
    db.refresh(db_url)
    
    return {
        "success": True,
        "short_code": short_code,
        "short_url": f"http://localhost:8000/{short_code}",
        "original_url": str(request.url),
        "created_at": db_url.created_at
    }

@app.get("/{short_code}")
def redirect_to_url(short_code: str, request: Request, db: Session = Depends(get_db)):
    db_url = db.query(URL).filter(URL.short_code == short_code).first()
    
    if not db_url:
        raise HTTPException(status_code=404, detail="Short URL not found")
    
    click = Click(
        short_code=short_code,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent", "Unknown")
    )
    db.add(click)
    db.commit()
    
    return RedirectResponse(url=db_url.original_url, status_code=307)

@app.get("/api/analytics/{short_code}")
def get_analytics(short_code: str, db: Session = Depends(get_db)):
    db_url = db.query(URL).filter(URL.short_code == short_code).first()
    
    if not db_url:
        raise HTTPException(status_code=404, detail="Short URL not found")
    
    clicks = db.query(Click).filter(Click.short_code == short_code).all()
    recent_clicks = db.query(Click).filter(
        Click.short_code == short_code
    ).order_by(Click.clicked_at.desc()).limit(20).all()
    
    return {
        "short_code": short_code,
        "original_url": db_url.original_url,
        "created_at": db_url.created_at,
        "total_clicks": len(clicks),
        "recent_clicks": [
            {
                "clicked_at": click.clicked_at,
                "ip_address": click.ip_address,
                "user_agent": click.user_agent
            }
            for click in recent_clicks
        ]
    }

@app.get("/api/urls")
def list_urls(db: Session = Depends(get_db)):
    urls = db.query(URL).all()
    
    return {
        "total_urls": len(urls),
        "urls": [
            {
                "short_code": url.short_code,
                "original_url": url.original_url,
                "created_at": url.created_at,
                "total_clicks": len(url.clicks),
                "short_url": f"http://localhost:8000/{url.short_code}"
            }
            for url in urls
        ]
    }

@app.delete("/api/urls/{short_code}")
def delete_url(short_code: str, db: Session = Depends(get_db)):
    db_url = db.query(URL).filter(URL.short_code == short_code).first()
    
    if not db_url:
        raise HTTPException(status_code=404, detail="Short URL not found")
    
    db.delete(db_url)
    db.commit()
    
    return {
        "success": True,
        "message": f"Short URL '{short_code}' deleted successfully"
    }

@app.get("/api/health")
def health_check():
    return {"status": "healthy", "service": "url-shortener"}