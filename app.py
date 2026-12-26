"""
WanderWise — Flask Backend Server
Provides static serving for the frontend and modular REST API endpoints for:
- AI Travel Assistant (rule-based engine, architected for future LLM integration)
- Smart Destination Finder
- Budget Optimizer
- Smart Packing List Generator
- Geocoding & Nearby Places Explorer (OpenStreetMap Nominatim + Overpass API)
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import deque
from datetime import date, datetime, timezone
from typing import Any

from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_dotenv_file(dotenv_path: str) -> None:
    """Load simple KEY=VALUE pairs from .env without requiring external dependencies."""
    if not os.path.isfile(dotenv_path):
        return
    try:
        with open(dotenv_path, "r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if (value.startswith('"') and value.endswith('"')) or (
                    value.startswith("'") and value.endswith("'")
                ):
                    value = value[1:-1]
                if key:
                    os.environ.setdefault(key, value)
    except OSError:
        pass


_load_dotenv_file(os.path.join(BASE_DIR, ".env"))

app = Flask(__name__, static_folder=None)

# Allow requests from VS Code Live Server (5500) and Flask's own origin (5000)
CORS(
    app,
    resources={
        r"/api/*": {
            "origins": [
                "http://127.0.0.1:5500",
                "http://localhost:5500",
                "http://127.0.0.1:5000",
                "http://localhost:5000",
            ],
            "methods": ["GET", "POST", "OPTIONS"],
            "allow_headers": ["Content-Type"],
            "expose_headers": ["Content-Disposition"],
        }
    },
)

# Polite User-Agent required by OpenStreetMap Nominatim / Overpass usage policies
OSM_USER_AGENT = "WanderWiseTravelPlanner/1.0 (Student-Project; localhost)"

# Simple in-memory caches with TTL to respect public API limits
_GEOCODE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_OVERPASS_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
GEOCODE_TTL_SECONDS = 3600
OVERPASS_TTL_SECONDS = 900


# ==============================================================================
# CURATED DESTINATION KNOWLEDGE BASE (INDIA & INTERNATIONAL)
# ==============================================================================

DESTINATIONS: list[dict[str, Any]] = [
    {
        "id": "goa",
        "name": "Goa",
        "country": "India",
        "scope": "domestic",
        "types": ["beaches", "relaxation", "adventure", "shopping"],
        "weather_tags": ["warm", "tropical", "pleasant"],
        "daily_cost_inr": 3200,
        "ideal_days": [3, 6],
        "best_time": "November to February",
        "image": "https://images.unsplash.com/photo-1512343879784-a960bf40e7f2?auto=format&fit=crop&w=900&q=80",
        "description": "Sun-drenched beaches, Portuguese heritage architecture, vibrant flea markets, and coastal seafood shacks.",
        "attractions": ["Baga & Calangute Beaches", "Basilica of Bom Jesus", "Fort Aguada", "Dudhsagar Falls", "Anjuna Flea Market"],
        "local_food": ["Goan Fish Curry", "Bebinca", "Prawn Balchao", "Xacuti"],
        "transport_tips": "Rent a scooter or use local taxis; Madgaon and Thivim are main rail hubs and Dabolim/Mopa are the airports."
    },
    {
        "id": "manali",
        "name": "Manali",
        "country": "India",
        "scope": "domestic",
        "types": ["mountains", "adventure", "nature", "relaxation"],
        "weather_tags": ["cool", "cold", "snowy", "pleasant"],
        "daily_cost_inr": 2800,
        "ideal_days": [4, 7],
        "best_time": "October to June (snow in Dec–Feb)",
        "image": "https://images.unsplash.com/photo-1626621341517-bbf3d9990a23?auto=format&fit=crop&w=900&q=80",
        "description": "Himalayan valley town surrounded by pine forests, snow-capped peaks, river rafting, and scenic mountain passes.",
        "attractions": ["Solang Valley", "Rohtang Pass", "Hadimba Devi Temple", "Old Manali", "Atal Tunnel"],
        "local_food": ["Siddu", "Himachali Dham", "Trout Fish", "Babru"],
        "transport_tips": "Overnight Volvo buses from Delhi/Chandigarh are popular; Bhuntar (Kullu) is the nearest airport."
    },
    {
        "id": "jaipur",
        "name": "Jaipur",
        "country": "India",
        "scope": "domestic",
        "types": ["historical", "shopping", "relaxation"],
        "weather_tags": ["pleasant", "warm"],
        "daily_cost_inr": 2700,
        "ideal_days": [3, 5],
        "best_time": "October to March",
        "image": "https://images.unsplash.com/photo-1477587458883-47145ed94245?auto=format&fit=crop&w=900&q=80",
        "description": "The Pink City of Rajasthan, famed for majestic hilltop forts, royal palaces, astronomy observatories, and vibrant bazaars.",
        "attractions": ["Amber Fort", "Hawa Mahal", "City Palace", "Jantar Mantar", "Johari Bazaar"],
        "local_food": ["Dal Baati Churma", "Pyaaz Kachori", "Ghevar", "Laal Maas"],
        "transport_tips": "Jaipur Metro, auto-rickshaws, and app cabs make getting around easy; well connected by rail and air."
    },
    {
        "id": "munnar",
        "name": "Munnar",
        "country": "India",
        "scope": "domestic",
        "types": ["nature", "mountains", "relaxation"],
        "weather_tags": ["cool", "pleasant"],
        "daily_cost_inr": 2900,
        "ideal_days": [3, 5],
        "best_time": "September to May",
        "image": "https://images.unsplash.com/photo-1593693397690-362cb9666fc2?auto=format&fit=crop&w=900&q=80",
        "description": "Misty Western Ghats hill station covered in emerald tea plantations, winding roads, and serene waterfalls.",
        "attractions": ["Eravikulam National Park", "Tea Museum", "Mattupetty Dam", "Top Station", "Attukad Waterfalls"],
        "local_food": ["Appam with Stew", "Kerala Parotta", "Malabar Biryani", "Cardamom Tea"],
        "transport_tips": "Fly into Kochi (COK) and take a scenic 4-hour cab or KSRTC bus up the hills."
    },
    {
        "id": "rishikesh",
        "name": "Rishikesh",
        "country": "India",
        "scope": "domestic",
        "types": ["adventure", "nature", "relaxation", "historical"],
        "weather_tags": ["pleasant", "cool"],
        "daily_cost_inr": 2200,
        "ideal_days": [2, 4],
        "best_time": "September to April",
        "image": "https://images.unsplash.com/photo-1591018653367-9c01498b3320?auto=format&fit=crop&w=900&q=80",
        "description": "Yoga capital on the banks of the Ganga offering white-water rafting, suspension bridges, and peaceful evening aarti.",
        "attractions": ["Laxman Jhula", "Triveni Ghat Aarti", "Beatles Ashram", "Neer Garh Waterfall", "Ganga River Rafting"],
        "local_food": ["Aloo Puri", "Chole Bhature", "Herbal Teas", "Ayurvedic Thali"],
        "transport_tips": "Nearest railhead is Haridwar/Rishikesh; Dehradun Jolly Grant airport is about 35 minutes away."
    },
    {
        "id": "udaipur",
        "name": "Udaipur",
        "country": "India",
        "scope": "domestic",
        "types": ["historical", "relaxation", "shopping"],
        "weather_tags": ["pleasant", "warm"],
        "daily_cost_inr": 3300,
        "ideal_days": [3, 5],
        "best_time": "October to March",
        "image": "https://images.unsplash.com/photo-1615836245337-f5b9b2303f10?auto=format&fit=crop&w=900&q=80",
        "description": "City of Lakes renowned for marble palaces, romantic boat rides on Lake Pichola, and Aravalli sunset viewpoints.",
        "attractions": ["City Palace Udaipur", "Lake Pichola Boat Ride", "Jag Mandir", "Sajjangarh Monsoon Palace", "Bagore Ki Haveli"],
        "local_food": ["Dal Baati", "Mirchi Bada", "Mawa Kachori", "Rajasthani Thali"],
        "transport_tips": "Compact old city is best explored on foot or auto-rickshaw; well linked via rail and Maharana Pratap Airport."
    },
    {
        "id": "leh-ladakh",
        "name": "Leh-Ladakh",
        "country": "India",
        "scope": "domestic",
        "types": ["adventure", "mountains", "nature"],
        "weather_tags": ["cold", "snowy", "cool"],
        "daily_cost_inr": 4200,
        "ideal_days": [5, 8],
        "best_time": "May to September",
        "image": "https://images.unsplash.com/photo-1581793745862-99fde7fa73d2?auto=format&fit=crop&w=900&q=80",
        "description": "High-altitude Himalayan desert featuring turquoise glacial lakes, ancient monasteries, and dramatic mountain passes.",
        "attractions": ["Pangong Tso Lake", "Nubra Valley", "Khardung La Pass", "Thiksey Monastery", "Magnetic Hill"],
        "local_food": ["Thukpa", "Momos", "Skyu", "Butter Tea"],
        "transport_tips": "Acclimatize for 24–48 hours after flying into Leh; hire local bikes or SUVs for Nubra and Pangong."
    },
    {
        "id": "andaman",
        "name": "Andaman Islands",
        "country": "India",
        "scope": "domestic",
        "types": ["beaches", "nature", "relaxation", "adventure"],
        "weather_tags": ["tropical", "warm", "pleasant"],
        "daily_cost_inr": 4800,
        "ideal_days": [4, 7],
        "best_time": "October to May",
        "image": "https://images.unsplash.com/photo-1544551763-46a013bb70d5?auto=format&fit=crop&w=900&q=80",
        "description": "Crystal-clear island archipelago with coral reefs, white-sand beaches, scuba diving, and historic Port Blair.",
        "attractions": ["Radhanagar Beach", "Cellular Jail", "Elephant Beach Snorkeling", "Neil Island", "Ross Island"],
        "local_food": ["Grilled Reef Fish", "Coconut Prawn Curry", "Lobster Thermidor", "Tropical Fruits"],
        "transport_tips": "Fly to Port Blair (IXZ) and take inter-island ferries (Makruzz/Green Ocean) to Havelock and Neil."
    },
    {
        "id": "darjeeling",
        "name": "Darjeeling",
        "country": "India",
        "scope": "domestic",
        "types": ["mountains", "nature", "relaxation", "historical"],
        "weather_tags": ["cool", "cold", "pleasant"],
        "daily_cost_inr": 2600,
        "ideal_days": [3, 5],
        "best_time": "March to May & October to December",
        "image": "https://images.unsplash.com/photo-1544735716-392fe2489ffa?auto=format&fit=crop&w=900&q=80",
        "description": "Charming colonial hill town famous for Kangchenjunga sunrises, heritage toy train rides, and aromatic tea estates.",
        "attractions": ["Tiger Hill Sunrise", "Darjeeling Himalayan Railway", "Batasia Loop", "Happy Valley Tea Estate", "Padmaja Naidu Zoo"],
        "local_food": ["Darjeeling Tea", "Steamed Momos", "Thukpa", "Sel Roti"],
        "transport_tips": "New Jalpaiguri (NJP) rail station and Bagdogra Airport (IXB) are ~3 hours below by shared cab."
    },
    {
        "id": "varanasi",
        "name": "Varanasi",
        "country": "India",
        "scope": "domestic",
        "types": ["historical", "relaxation"],
        "weather_tags": ["pleasant", "warm"],
        "daily_cost_inr": 2100,
        "ideal_days": [2, 4],
        "best_time": "October to March",
        "image": "https://images.unsplash.com/photo-1561361513-2d000a50f0dc?auto=format&fit=crop&w=900&q=80",
        "description": "One of the world's oldest living cities, offering sacred riverfront ghats, sunrise boat rides, and timeless heritage.",
        "attractions": ["Dashashwamedh Ghat", "Kashi Vishwanath Corridor", "Assi Ghat", "Sarnath", "Ramnagar Fort"],
        "local_food": ["Banarasi Paan", "Kachori Sabzi", "Malaiyyo", "Tamatar Chaat"],
        "transport_tips": "Walk along the ghats, use e-rickshaws in town, and book sunrise boats directly at the ghats."
    },
    {
        "id": "bali",
        "name": "Bali",
        "country": "Indonesia",
        "scope": "international",
        "types": ["beaches", "nature", "relaxation", "adventure"],
        "weather_tags": ["tropical", "warm", "pleasant"],
        "daily_cost_inr": 6500,
        "ideal_days": [5, 8],
        "best_time": "April to October",
        "image": "https://images.unsplash.com/photo-1537996194471-e657df975ab4?auto=format&fit=crop&w=900&q=80",
        "description": "Island of the Gods blending emerald rice terraces, dramatic sea temples, surf beaches, and wellness retreats.",
        "attractions": ["Ubud Rice Terraces", "Uluwatu Temple", "Nusa Penida", "Tanah Lot", "Seminyak Beach"],
        "local_food": ["Nasi Goreng", "Mie Goreng", "Satay Lilit", "Smoothie Bowls"],
        "transport_tips": "Use Grab/Gojek apps or hire a private day driver for Ubud, Uluwatu, and north Bali trips."
    },
    {
        "id": "dubai",
        "name": "Dubai",
        "country": "UAE",
        "scope": "international",
        "types": ["shopping", "adventure", "beaches", "relaxation"],
        "weather_tags": ["warm", "pleasant"],
        "daily_cost_inr": 11500,
        "ideal_days": [4, 6],
        "best_time": "November to March",
        "image": "https://images.unsplash.com/photo-1512453979798-5ea266f8880c?auto=format&fit=crop&w=900&q=80",
        "description": "Futuristic desert metropolis combining record-breaking skyscrapers, luxury malls, desert safaris, and waterfront promenades.",
        "attractions": ["Burj Khalifa", "Dubai Mall & Fountain", "Desert Safari", "Palm Jumeirah", "Al Fahidi Historical District"],
        "local_food": ["Shawarma", "Al Harees", "Luqaimat", "Arabic Mezze"],
        "transport_tips": "Get a Nol Card for the clean, fast Dubai Metro; taxis are metered and widely available."
    },
    {
        "id": "singapore",
        "name": "Singapore",
        "country": "Singapore",
        "scope": "international",
        "types": ["shopping", "nature", "relaxation", "adventure"],
        "weather_tags": ["tropical", "warm"],
        "daily_cost_inr": 12000,
        "ideal_days": [4, 6],
        "best_time": "February to April & July to September",
        "image": "https://images.unsplash.com/photo-1525625293386-3f8f99389edd?auto=format&fit=crop&w=900&q=80",
        "description": "Clean futuristic garden city packed with biodomes, theme parks, multicultural neighborhoods, and hawker cuisine.",
        "attractions": ["Gardens by the Bay", "Marina Bay Sands", "Sentosa Island", "Chinatown & Little India", "Jewel Changi"],
        "local_food": ["Hainanese Chicken Rice", "Laksa", "Chilli Crab", "Kaya Toast"],
        "transport_tips": "Tap a contactless card or EZ-Link on the MRT subway network—it reaches nearly every attraction."
    },
    {
        "id": "thailand",
        "name": "Bangkok & Phuket",
        "country": "Thailand",
        "scope": "international",
        "types": ["beaches", "shopping", "adventure", "historical"],
        "weather_tags": ["tropical", "warm"],
        "daily_cost_inr": 6000,
        "ideal_days": [5, 8],
        "best_time": "November to March",
        "image": "https://images.unsplash.com/photo-1508009603885-50cf7c579365?auto=format&fit=crop&w=900&q=80",
        "description": "Golden temples, bustling night markets, street food paradise, and turquoise Andaman islands.",
        "attractions": ["Grand Palace Bangkok", "Chatuchak Market", "Phi Phi Islands", "Wat Arun", "Patong & Kata Beaches"],
        "local_food": ["Pad Thai", "Tom Yum Soup", "Green Curry", "Mango Sticky Rice"],
        "transport_tips": "BTS Skytrain and MRT beat Bangkok traffic; take short domestic flights between Bangkok and Phuket."
    },
    {
        "id": "paris",
        "name": "Paris",
        "country": "France",
        "scope": "international",
        "types": ["historical", "shopping", "relaxation"],
        "weather_tags": ["cool", "pleasant"],
        "daily_cost_inr": 15500,
        "ideal_days": [4, 7],
        "best_time": "April to June & September to October",
        "image": "https://images.unsplash.com/photo-1502602898657-3e91760cbb34?auto=format&fit=crop&w=900&q=80",
        "description": "Iconic European capital of art, café culture, riverside boulevards, and world-famous architectural landmarks.",
        "attractions": ["Eiffel Tower", "Louvre Museum", "Montmartre", "Seine River Cruise", "Champs-Élysées"],
        "local_food": ["Croissants", "Crêpes", "Ratatouille", "Macarons"],
        "transport_tips": "Paris Metro + RER trains connect the whole city and airports; pre-book major museum entry slots."
    },
    {
        "id": "tokyo",
        "name": "Tokyo",
        "country": "Japan",
        "scope": "international",
        "types": ["shopping", "historical", "adventure", "nature"],
        "weather_tags": ["cool", "pleasant"],
        "daily_cost_inr": 13500,
        "ideal_days": [5, 8],
        "best_time": "March to May & October to November",
        "image": "https://images.unsplash.com/photo-1540959733332-eab4deabeeaf?auto=format&fit=crop&w=900&q=80",
        "description": "Neon-lit futuristic districts standing beside serene Shinto shrines, bullet trains, and Michelin-level street food.",
        "attractions": ["Shibuya Crossing", "Senso-ji Temple", "Shinjuku Gyoen", "teamLab Planets", "Akihabara"],
        "local_food": ["Ramen", "Sushi", "Tempura", "Matcha Desserts"],
        "transport_tips": "Load a Suica/Pasmo card on your phone or card for seamless JR and Tokyo Metro rides."
    },
    {
        "id": "swiss-alps",
        "name": "Interlaken & Swiss Alps",
        "country": "Switzerland",
        "scope": "international",
        "types": ["mountains", "nature", "adventure", "relaxation"],
        "weather_tags": ["cold", "snowy", "cool"],
        "daily_cost_inr": 19000,
        "ideal_days": [5, 8],
        "best_time": "June to September (hiking) & December to March (snow)",
        "image": "https://images.unsplash.com/photo-1530122037265-a5f1f91d3b99?auto=format&fit=crop&w=900&q=80",
        "description": "Alpine peaks, glacial lakes, panoramic mountain railways, and postcard-perfect wooden chalets.",
        "attractions": ["Jungfraujoch", "Lauterbrunnen Valley", "Lake Brienz", "Grindelwald First", "Mount Titlis"],
        "local_food": ["Cheese Fondue", "Rösti", "Swiss Chocolate", "Raclette"],
        "transport_tips": "Consider a Swiss Half Fare Card or Swiss Travel Pass for scenic trains, buses, and lake ferries."
    },
    {
        "id": "maldives",
        "name": "Maldives",
        "country": "Maldives",
        "scope": "international",
        "types": ["beaches", "relaxation", "nature"],
        "weather_tags": ["tropical", "warm"],
        "daily_cost_inr": 17000,
        "ideal_days": [4, 6],
        "best_time": "November to April",
        "image": "https://images.unsplash.com/photo-1514282401047-d79a71a590e8?auto=format&fit=crop&w=900&q=80",
        "description": "Turquoise lagoons, coral reefs, overwater villas, and tranquil island sunsets in the Indian Ocean.",
        "attractions": ["Maafushi Island", "Male Fish Market", "Coral Reef Snorkeling", "Sandbank Excursions", "Sunset Dolphin Cruise"],
        "local_food": ["Mas Huni", "Garudhiya Fish Soup", "Grilled Seafood", "Coconut Curries"],
        "transport_tips": "Local inhabited islands like Maafushi offer affordable guesthouses and public speedboats from Male."
    },
    {
        "id": "kerala",
        "name": "Kerala",
        "country": "India",
        "scope": "domestic",
        "types": ["nature", "beaches", "relaxation", "mountains"],
        "weather_tags": ["tropical", "pleasant", "warm"],
        "daily_cost_inr": 2500,
        "ideal_days": [4, 7],
        "best_time": "September to March",
        "image": "https://images.unsplash.com/photo-1602216056096-3b40cc0c9944?auto=format&fit=crop&w=900&q=80",
        "description": "God's Own Country — tranquil Alleppey backwaters, misty Munnar tea hills, Fort Kochi heritage, and palm-lined Kovalam beaches.",
        "attractions": ["Fort Kochi & Chinese Fishing Nets", "Munnar Tea Plantations", "Alleppey Backwaters & Shikara Ride", "Thekkady Periyar Wildlife Sanctuary", "Varkala Cliff Beach"],
        "local_food": ["Appam with Vegetable/Chicken Stew", "Kerala Sadya", "Puttu & Kadala Curry", "Karimeen Pollichathu", "Malabar Parotta"],
        "transport_tips": "KSRTC buses and Indian Railways connect Kochi, Alleppey, and Trivandrum affordably; local ferries across Vembanad Lake cost under ₹50."
    },
    {
        "id": "mumbai",
        "name": "Mumbai",
        "country": "India",
        "scope": "domestic",
        "types": ["historical", "shopping", "beaches", "relaxation"],
        "weather_tags": ["warm", "tropical", "pleasant"],
        "daily_cost_inr": 3200,
        "ideal_days": [2, 4],
        "best_time": "November to February",
        "image": "https://images.unsplash.com/photo-1570168007204-dfb528c6958f?auto=format&fit=crop&w=900&q=80",
        "description": "India's energetic financial & cinema capital blending Victorian Gothic heritage, coastal promenades, street food, and island caves.",
        "attractions": ["Gateway of India", "Marine Drive Promenade", "Elephanta Caves", "Chhatrapati Shivaji Maharaj Terminus", "Colaba Causeway & Bandra Bandstand"],
        "local_food": ["Vada Pav", "Pav Bhaji", "Bombay Sandwich", "Bhel Puri at Juhu", "Keema Pav"],
        "transport_tips": "Mumbai Suburban Local Trains, BEST buses, and Metro lines are fastest and cheapest; metered black-and-yellow taxis cover South Mumbai."
    },
    {
        "id": "shimla",
        "name": "Shimla",
        "country": "India",
        "scope": "domestic",
        "types": ["mountains", "historical", "nature", "relaxation"],
        "weather_tags": ["cool", "cold", "snowy", "pleasant"],
        "daily_cost_inr": 2500,
        "ideal_days": [3, 5],
        "best_time": "March to June & December to February",
        "image": "https://images.unsplash.com/photo-1597074866923-dc0589150358?auto=format&fit=crop&w=900&q=80",
        "description": "Classic Himalayan hill station famed for Mall Road, cedar forests, Viceregal heritage, and the scenic Kalka–Shimla toy train.",
        "attractions": ["The Ridge & Mall Road", "Jakhoo Temple", "Kufri Snow Point", "Christ Church", "Kalka–Shimla Heritage Toy Train"],
        "local_food": ["Chana Madra", "Sidu", "Babru", "Tibetan Momos & Thukpa"],
        "transport_tips": "Take the Kalka–Shimla narrow-gauge toy train or HRTC buses from Chandigarh/Delhi; Mall Road is pedestrian-only."
    },
    {
        "id": "delhi",
        "name": "Delhi",
        "country": "India",
        "scope": "domestic",
        "types": ["historical", "shopping", "relaxation"],
        "weather_tags": ["pleasant", "warm", "cool"],
        "daily_cost_inr": 2600,
        "ideal_days": [2, 5],
        "best_time": "October to March",
        "image": "https://images.unsplash.com/photo-1587474260584-136574528ed5?auto=format&fit=crop&w=900&q=80",
        "description": "India's historic capital uniting Mughal forts, UNESCO tombs, leafy gardens, bustling Chandni Chowk bazaars, and modern cafés.",
        "attractions": ["Red Fort & Chandni Chowk", "Qutub Minar", "Humayun's Tomb", "India Gate & Kartavya Path", "Lotus Temple & Hauz Khas"],
        "local_food": ["Chole Bhature", "Paranthe Wali Gali Parathas", "Aloo Tikki Chaat", "Butter Chicken & Kebabs"],
        "transport_tips": "Delhi Metro reaches virtually every monument cleanly and cheaply; buy a Tourist Smart Card for unlimited rides."
    },
    {
        "id": "bengaluru",
        "name": "Bengaluru",
        "country": "India",
        "scope": "domestic",
        "types": ["nature", "shopping", "relaxation", "historical"],
        "weather_tags": ["pleasant", "cool"],
        "daily_cost_inr": 2800,
        "ideal_days": [2, 4],
        "best_time": "Year-round (best Oct to Feb)",
        "image": "https://images.unsplash.com/photo-1596176530529-78163a4f7af2?auto=format&fit=crop&w=900&q=80",
        "description": "India's Garden City & tech hub featuring lush botanical parks, filter-coffee heritage, vibrant breweries, and nearby hill day-trips.",
        "attractions": ["Lalbagh Botanical Garden", "Cubbon Park", "Bangalore Palace", "Tipu Sultan's Summer Palace", "Nandi Hills Sunrise"],
        "local_food": ["Masala Dosa (CTR / Vidyarthi Bhavan)", "Bisi Bele Bath", "Filter Coffee", "Idli Vada & Chow Chow Bath"],
        "transport_tips": "Namma Metro connects major hubs; BMTC Vayu Vajra buses link Kempegowda Airport affordably."
    },
    {
        "id": "ooty",
        "name": "Ooty",
        "country": "India",
        "scope": "domestic",
        "types": ["mountains", "nature", "relaxation"],
        "weather_tags": ["cool", "pleasant"],
        "daily_cost_inr": 2400,
        "ideal_days": [3, 5],
        "best_time": "October to June",
        "image": "https://images.unsplash.com/photo-1589136777351-fdc9c9cab193?auto=format&fit=crop&w=900&q=80",
        "description": "Queen of the Nilgiris offering eucalyptus-scented hills, heritage Nilgiri Mountain Railway rides, botanical gardens, and misty lakes.",
        "attractions": ["Ooty Botanical Gardens", "Doddabetta Peak", "Ooty Lake Boating", "Nilgiri Mountain Railway to Coonoor", "Pykara Waterfalls"],
        "local_food": ["Homemade Nilgiri Chocolates", "Varkey Biscuits", "Nilgiri Tea", "Chettinad & South Indian Thali"],
        "transport_tips": "Reach via Coimbatore (CJB) or Mettupalayam, then take the scenic Nilgiri Toy Train or TNSTC hill buses."
    },
    {
        "id": "kashmir",
        "name": "Kashmir",
        "country": "India",
        "scope": "domestic",
        "types": ["mountains", "nature", "adventure", "relaxation"],
        "weather_tags": ["cold", "snowy", "cool", "pleasant"],
        "daily_cost_inr": 3600,
        "ideal_days": [4, 7],
        "best_time": "April to October (blooms) & Dec to Feb (snow)",
        "image": "https://images.unsplash.com/photo-1595815771614-ade9d652a65d?auto=format&fit=crop&w=900&q=80",
        "description": "Paradise on Earth — Dal Lake shikara rides, Gulmarg gondola peaks, Pahalgam pine valleys, and Mughal terraced gardens.",
        "attractions": ["Dal Lake Shikara & Houseboats (Srinagar)", "Gulmarg Gondola", "Pahalgam & Betaab Valley", "Mughal Gardens (Nishat & Shalimar)", "Sonamarg Meadow"],
        "local_food": ["Kahwa Saffron Tea", "Rogan Josh", "Yakhni Pulao", "Dum Aloo & Sheermal"],
        "transport_tips": "Fly into Srinagar (SXR) and use shared cabs or pre-negotiated local taxis for Gulmarg, Pahalgam, and Sonamarg."
    },
    {
        "id": "hyderabad",
        "name": "Hyderabad",
        "country": "India",
        "scope": "domestic",
        "types": ["historical", "shopping", "relaxation"],
        "weather_tags": ["warm", "pleasant"],
        "daily_cost_inr": 2500,
        "ideal_days": [2, 4],
        "best_time": "October to March",
        "image": "https://images.unsplash.com/photo-1572445271230-a78b5944a659?auto=format&fit=crop&w=900&q=80",
        "description": "City of Pearls blending Qutb Shahi forts, iconic Charminar bazaars, lakeside promenades, and world-famous biryani.",
        "attractions": ["Charminar & Laad Bazaar", "Golconda Fort", "Chowmahalla Palace", "Hussain Sagar Lake", "Ramoji Film City"],
        "local_food": ["Hyderabadi Dum Biryani", "Haleem", "Irani Chai & Osmania Biscuits", "Double Ka Meetha"],
        "transport_tips": "Hyderabad Metro Rail connects major IT and heritage corridors; use MMTS trains or shared autos in Old City."
    },
    {
        "id": "chennai",
        "name": "Chennai",
        "country": "India",
        "scope": "domestic",
        "types": ["beaches", "historical", "shopping", "relaxation"],
        "weather_tags": ["warm", "tropical"],
        "daily_cost_inr": 2400,
        "ideal_days": [2, 4],
        "best_time": "November to February",
        "image": "https://images.unsplash.com/photo-1582510003544-4d00b7f74220?auto=format&fit=crop&w=900&q=80",
        "description": "Gateway to South India featuring Marina Beach, Dravidian temple architecture, classical arts, and coastal Mahabalipuram day trips.",
        "attractions": ["Marina Beach Sunrise", "Kapaleeshwarar Temple (Mylapore)", "Fort St. George", "Santhome Cathedral", "Mahabalipuram Shore Temple"],
        "local_food": ["Idli, Medu Vada & Sambar", "Filter Kaapi", "Chettinad Meals", "Sundal at Marina Beach"],
        "transport_tips": "Chennai Metro, suburban MRTS trains, and MTC buses make coastal and central city travel very economical."
    },
]

DESTINATION_BY_KEYWORD: dict[str, dict[str, Any]] = {}
for _dest in DESTINATIONS:
    DESTINATION_BY_KEYWORD[_dest["name"].lower()] = _dest
    DESTINATION_BY_KEYWORD[_dest["id"].lower()] = _dest
DESTINATION_BY_KEYWORD.update({
    "ladakh": next(d for d in DESTINATIONS if d["id"] == "leh-ladakh"),
    "leh": next(d for d in DESTINATIONS if d["id"] == "leh-ladakh"),
    "bangkok": next(d for d in DESTINATIONS if d["id"] == "thailand"),
    "phuket": next(d for d in DESTINATIONS if d["id"] == "thailand"),
    "thailand": next(d for d in DESTINATIONS if d["id"] == "thailand"),
    "switzerland": next(d for d in DESTINATIONS if d["id"] == "swiss-alps"),
    "interlaken": next(d for d in DESTINATIONS if d["id"] == "swiss-alps"),
    "kochi": next(d for d in DESTINATIONS if d["id"] == "kerala"),
    "alleppey": next(d for d in DESTINATIONS if d["id"] == "kerala"),
    "alappuzha": next(d for d in DESTINATIONS if d["id"] == "kerala"),
    "kovalam": next(d for d in DESTINATIONS if d["id"] == "kerala"),
    "wayanad": next(d for d in DESTINATIONS if d["id"] == "kerala"),
    "bombay": next(d for d in DESTINATIONS if d["id"] == "mumbai"),
    "new delhi": next(d for d in DESTINATIONS if d["id"] == "delhi"),
    "bangalore": next(d for d in DESTINATIONS if d["id"] == "bengaluru"),
    "udhagamandalam": next(d for d in DESTINATIONS if d["id"] == "ooty"),
    "coonoor": next(d for d in DESTINATIONS if d["id"] == "ooty"),
    "srinagar": next(d for d in DESTINATIONS if d["id"] == "kashmir"),
    "gulmarg": next(d for d in DESTINATIONS if d["id"] == "kashmir"),
    "pahalgam": next(d for d in DESTINATIONS if d["id"] == "kashmir"),
    "jammu and kashmir": next(d for d in DESTINATIONS if d["id"] == "kashmir"),
})

INTERNATIONAL_HINTS = {
    "bali", "dubai", "uae", "singapore", "thailand", "bangkok", "phuket",
    "paris", "france", "london", "uk", "tokyo", "japan", "swiss", "switzerland",
    "interlaken", "zurich", "maldives", "europe", "usa", "new york", "vietnam",
    "hanoi", "bali", "indonesia", "malaysia", "kuala lumpur", "sri lanka",
    "colombo", "nepal", "kathmandu", "italy", "rome", "spain", "barcelona",
    "australia", "sydney", "canada", "toronto", "turkey", "istanbul"
}

# Rich destination-specific day-zone modules ordered geographically & logically:
# Day 1 -> zones[0], middle days -> zones[1:-1] (never repeating across days 1..N),
# Final day -> zones[-1] (Departure & local shopping).
DESTINATION_DAY_MODULES: dict[str, list[dict[str, str]]] = {
    "shimla": [
        {
            "title": "Mall Road, Christ Church & The Ridge",
            "zone": "Central Shimla",
            "spot": "The Ridge & Mall Road",
            "morning": "Arrive in Shimla, check in to your stay near the hill town centre, and rest after your mountain journey.",
            "afternoon": "Take an unhurried heritage walk along The Ridge, visit historic Christ Church, and soak in cedar ridge views from Scandal Point.",
            "evening": "Stroll the vehicle-free Mall Road promenade as hill lights come on and dine on warm Himachali Chana Madra.",
            "food": "Chana Madra & café bakery treats on Mall Road",
        },
        {
            "title": "Jakhoo Temple & Viceregal Heritage",
            "zone": "Jakhoo Hill & Observatory Hill",
            "spot": "Jakhoo Temple & Viceregal Lodge",
            "morning": "Climb through oak forest trails (or take the Jakhoo ropeway) to Jakhoo Temple at Shimla's highest peak for sweeping Himalayan views.",
            "afternoon": "Tour the British-era Viceregal Lodge (Indian Institute of Advanced Study) gardens and pine-shaded heritage halls on Observatory Hill.",
            "evening": "Browse hand-carved wooden crafts and walking sticks at Lakkar Bazaar and sample freshly steamed Himachali Sidu.",
            "food": "Himachali Sidu with walnut chutney at Lakkar Bazaar",
        },
        {
            "title": "Kufri Sightseeing & Ridge Adventure",
            "zone": "Kufri Mountain Belt",
            "spot": "Kufri & Mahasu Peak",
            "morning": "Head out early to Kufri (~16 km from Shimla) for crisp mountain air and panoramic views toward the snow ridges from Mahasu Peak.",
            "afternoon": "Enjoy outdoor activities around Kufri's scenic trails, Indira Tourist Park, or winter snow slopes depending on the season.",
            "evening": "Return to Shimla by dusk for steaming bowls of Tibetan Thukpa and crisp momos.",
            "food": "Hot Tibetan Momos & Thukpa",
        },
        {
            "title": "Mashobra & Naldehra Cedar Glades",
            "zone": "Mashobra – Naldehra Circuit",
            "spot": "Mashobra & Naldehra Golf Course",
            "morning": "Drive along quiet apple-orchard roads to Mashobra and take a peaceful forest walk through Craignano Nature Park.",
            "afternoon": "Continue to Naldehra's historic pine-rimmed golf course glade and picnic facing the deep Sutlej valley ridges.",
            "evening": "Relax back in Shimla over hot Pahari Kahwa tea and sunset mountain views.",
            "food": "Tudkiya Bhath & hot Pahari Tea",
        },
        {
            "title": "Green Valley & Himalayan Nature Park",
            "zone": "Chharabra & Kufri Reserve",
            "spot": "Green Valley & Himalayan Nature Park",
            "morning": "Stop at Green Valley viewpoint in morning light to photograph dense deodar forests sweeping into deep Himalayan gorges.",
            "afternoon": "Explore Himalayan Nature Park to spot regional wildlife and rare pheasants along shaded alpine forest paths.",
            "evening": "Unwind at a calm hillside café in Chotta Shimla with local snacks and warm ginger-lemon tea.",
            "food": "Pahari Rajma Chawal & ginger-lemon tea",
        },
        {
            "title": "Chadwick Falls & Cultural Shimla",
            "zone": "Glen Forest & Summer Hill",
            "spot": "Chadwick Falls & Himachal State Museum",
            "morning": "Hike down the cool Glen pine forest trail to cascading Chadwick Falls for refreshing mist and birdwatching.",
            "afternoon": "Visit the Himachal State Museum at Inverarm Hill (or scenic hilltop Tara Devi Temple) for regional Pahari art and heritage.",
            "evening": "Enjoy a tranquil twilight walk near Summer Hill and spot the narrow-gauge mountain railway line curving below.",
            "food": "Crispy Babru (stuffed black-gram flatbread) & chutney",
        },
        {
            "title": "Shopping, Local Food & Departure",
            "zone": "Lower Bazaar & Heritage Railway",
            "spot": "Lower Bazaar & Shimla Old Station",
            "morning": "Savour a relaxed mountain breakfast, visit Gaiety Heritage Cultural Complex, or view the historic Kalka–Shimla Toy Train platform.",
            "afternoon": "Pick up Kullu shawls, caps, jams, and local spices at Lower Bazaar before packing up and checking out.",
            "evening": "Depart Shimla with mountain memories on your return train, bus, or drive.",
            "food": "Mittha & classic Himachali lunch before departure",
        },
    ],
    "goa": [
        {
            "title": "Arrival, Calangute & Baga Coastline",
            "zone": "North Goa Shores",
            "spot": "Baga & Calangute Beaches",
            "morning": "Arrive in Goa, check in to your beach stay, and freshen up for coastal sunshine.",
            "afternoon": "Explore Calangute's golden shoreline and grab a laid-back lunch of Goan Fish Curry & rice at a seaside shack.",
            "evening": "Watch sunset along Baga Beach and experience the lively coastal promenade.",
            "food": "Goan Fish Curry & Sol Kadhi",
        },
        {
            "title": "Fort Aguada, Sinquerim & Candolim",
            "zone": "Aguada Peninsula",
            "spot": "Fort Aguada & Sinquerim Beach",
            "morning": "Visit 17th-century Fort Aguada overlooking the Arabian Sea convergence and tour its historic lighthouse ramparts.",
            "afternoon": "Spend the afternoon along peaceful Sinquerim and Candolim beaches with optional water-sports or shaded beach lounges.",
            "evening": "Enjoy coastal Prawn Balchao and live acoustic music at a Candolim café.",
            "food": "Prawn Balchao & grilled coastal catch",
        },
        {
            "title": "Old Goa UNESCO Heritage & Fontainhas",
            "zone": "Old Goa & Panaji",
            "spot": "Basilica of Bom Jesus & Fontainhas",
            "morning": "Step into Goa's Portuguese-era history at the UNESCO Basilica of Bom Jesus and Se Cathedral in Old Goa.",
            "afternoon": "Cross into Panaji's vibrant Fontainhas Latin Quarter to wander pastel-colored lanes and visit local bakeries for layered Bebinca.",
            "evening": "Walk along the Mandovi Riverfront promenade in Panaji at dusk.",
            "food": "Layered Bebinca & Goan Cafreal",
        },
        {
            "title": "Chapora Fort, Vagator & Anjuna Markets",
            "zone": "Bardez Cliff Coast",
            "spot": "Chapora Fort & Anjuna Market",
            "morning": "Climb up to Chapora Fort for panoramic views over Vagator Beach's dramatic red cliffs and coconut groves.",
            "afternoon": "Browse handmade jewellery, textiles, and spice stalls around Anjuna Flea Market and nearby hillside cafés.",
            "evening": "Catch one of Goa's finest golden sunsets from Vagator cliffs followed by coastal dinner.",
            "food": "Goan Xacuti & coconut seafood platter",
        },
        {
            "title": "Dudhsagar Waterfalls & Spice Plantation",
            "zone": "Mollem & Ponda Hinterland",
            "spot": "Dudhsagar Falls & Spice Groves",
            "morning": "Take an early hinterland excursion toward Mollem National Park for the roaring multi-tiered Dudhsagar Waterfalls.",
            "afternoon": "Tour a traditional Ponda spice plantation (pepper, vanilla, nutmeg) with an authentic Goan buffet lunch on banana leaves.",
            "evening": "Return to your coastal base for a relaxed evening rest.",
            "food": "Traditional Ponda spice-plantation thali",
        },
        {
            "title": "South Goa Serenity & Cabo de Rama",
            "zone": "South Goa Coast",
            "spot": "Colva Beach & Cabo de Rama Fort",
            "morning": "Head south to calmer palm-fringed sands at Colva or Benaulim Beach away from north crowds.",
            "afternoon": "Drive to dramatic cliffside Cabo de Rama Fort facing quiet turquoise coves for afternoon ocean breezes.",
            "evening": "Enjoy a peaceful beachside dinner under starry skies at Palolem or Benaulim.",
            "food": "Serradura dessert & Goan vindaloo",
        },
        {
            "title": "Dona Paula, Souvenir Shopping & Departure",
            "zone": "Panaji Markets & Transit",
            "spot": "Dona Paula Jetty & Panaji Market",
            "morning": "Visit Dona Paula sea-viewpoint in crisp morning light and enjoy a leisurely Goan café breakfast.",
            "afternoon": "Shop for roasted cashews and coastal spices in Panaji Market before packing up and checking out.",
            "evening": "Transfer to the station or airport for your journey home.",
            "food": "Ros Omelette / Poee bread & local coffee",
        },
    ],
    "kerala": [
        {
            "title": "Fort Kochi Heritage & Harbour Walk",
            "zone": "Fort Kochi & Mattancherry",
            "spot": "Fort Kochi & Chinese Fishing Nets",
            "morning": "Arrive in Kerala (Kochi), check in, and settle in amid coastal spice-port heritage.",
            "afternoon": "Explore Mattancherry's fragrant Jew Town spice lanes, Dutch Palace, and St. Francis Church, followed by Appam with stew.",
            "evening": "Watch fishermen haul the iconic Chinese Fishing Nets at Fort Kochi jetty during golden sunset.",
            "food": "Appam with Vegetable/Chicken Stew",
        },
        {
            "title": "Munnar Emerald Tea Hills Drive",
            "zone": "Western Ghats & Munnar",
            "spot": "Munnar Tea Plantations & Tea Museum",
            "morning": "Ascend scenic Western Ghats roads to Munnar, stopping by Cheeyappara and Valara waterfalls en route.",
            "afternoon": "Tour the Tata Tea Museum to watch orthodox leaf processing and taste fresh aromatic cardamom mountain tea.",
            "evening": "Stroll misty Munnar town market and Blossom Hydel Park gardens.",
            "food": "Cardamom Chai & Kerala Parotta with curry",
        },
        {
            "title": "Eravikulam National Park & Top Station",
            "zone": "Munnar High Ranges",
            "spot": "Eravikulam National Park & Mattupetty Dam",
            "morning": "Visit rolling shola grasslands at Eravikulam National Park (home to endangered Nilgiri Tahr) in morning mist.",
            "afternoon": "Pause at Mattupetty Dam and Echo Point before continuing up to Top Station for expansive valley views.",
            "evening": "Relax at your hill stay amid cool plantation breezes and Malabar Biryani dinner.",
            "food": "Malabar Biryani & hot banana fritters (Pazham Pori)",
        },
        {
            "title": "Thekkady Periyar Wildlife & Spice Groves",
            "zone": "Periyar & Cardamom Hills",
            "spot": "Periyar Wildlife Sanctuary",
            "morning": "Travel toward Thekkady through cardamom hills and take a tranquil boat cruise on Periyar Lake looking for wild elephants.",
            "afternoon": "Walk through an organic pepper, cinnamon, and coffee spice estate in Kumily.",
            "evening": "Attend a traditional Kalaripayattu martial-arts or Kathakali cultural performance.",
            "food": "Puttu with Kadala Curry & spiced tea",
        },
        {
            "title": "Alleppey Backwaters & Palm Canals",
            "zone": "Kuttanad Backwaters",
            "spot": "Alleppey Backwaters",
            "morning": "Descend to Alleppey (Alappuzha), the Venice of the East, and board a peaceful shikara or traditional houseboat.",
            "afternoon": "Glide past emerald paddy fields, coconut lagoons, and village waterways while enjoying freshly cooked Karimeen Pollichathu.",
            "evening": "Watch lantern reflections shimmer on Vembanad Lake at dusk.",
            "food": "Karimeen Pollichathu (pearl-spot fish wrapped in banana leaf)",
        },
        {
            "title": "Varkala Red Cliffs & Coastal Breeze",
            "zone": "Varkala Coast",
            "spot": "Varkala Cliff Beach",
            "morning": "Travel south to dramatic laterite Varkala Cliffs overlooking turquoise Arabian Sea waves.",
            "afternoon": "Walk down to serene Papanasam Beach, visit ancient Janardanaswamy Temple, and relax at a shaded cliff café.",
            "evening": "Savour a golden coastal sunset along Varkala Cliff with fresh seafood and local filter coffee.",
            "food": "Kerala Sadya / coastal platter on Varkala Cliff",
        },
        {
            "title": "Kovalam Lighthouse & Departure",
            "zone": "Kovalam & Trivandrum",
            "spot": "Kovalam Beach & Handicrafts",
            "morning": "Take a refreshing morning stroll beneath Kovalam's striped Lighthouse Beach and enjoy a traditional South Indian breakfast.",
            "afternoon": "Pick up Kerala banana chips, aromatic spices, and Kasavu textiles before packing and checking out.",
            "evening": "Transfer to Trivandrum or Kochi airport/railway station for your trip home.",
            "food": "Idiyappam, egg/veg roast & South Indian filter coffee",
        },
    ],
    "manali": [
        {
            "title": "Arrival, Hadimba Forest & Old Manali",
            "zone": "Manali Town & Cedar Forest",
            "spot": "Hadimba Devi Temple & Old Manali",
            "morning": "Arrive in Manali, check in to your mountain hotel or homestay, and unwind by pine-clad valley views.",
            "afternoon": "Walk among towering deodars to centuries-old wooden Hadimba Devi Temple and nearby Club House riverside.",
            "evening": "Explore cosy cafés and riverside lanes in Old Manali while tasting warm Himachali Siddu.",
            "food": "Himachali Siddu & mountain herb tea",
        },
        {
            "title": "Solang Valley Alpine Adventure",
            "zone": "Solang – Beas Kund Corridor",
            "spot": "Solang Valley",
            "morning": "Set off early to Solang Valley, surrounded by crisp snow-dusted peaks and open alpine meadows.",
            "afternoon": "Take the Solang ropeway, try seasonal paragliding or zorbing, or hike toward scenic Anjani Mahadev shrine.",
            "evening": "Return to Mall Road Manali for hot ginger honey tea and Tibetan thukpa.",
            "food": "Local Trout Fish or hot Tibetan Thukpa",
        },
        {
            "title": "Atal Tunnel & Sissu Waterfall",
            "zone": "Lahaul Valley across Pir Panjal",
            "spot": "Atal Tunnel & Sissu",
            "morning": "Drive through the iconic 9 km Atal Tunnel emerging dramatically into crisp, stark peaks of Lahaul Valley.",
            "afternoon": "Relax beside Sissu Lake and gaze across at the tall Sissu Waterfall cascading down rocky slopes.",
            "evening": "Cross back to Manali before evening chill sets in for dinner.",
            "food": "Hot Rajma Chawal & steamed momos",
        },
        {
            "title": "Rohtang / Gulaba High-Altitude Vistas",
            "zone": "Rohtang Pass Highway",
            "spot": "Rohtang Pass / Gulaba Snowpoint",
            "morning": "Take an early permit drive up toward Gulaba and Rohtang Pass (open May–Nov, or snowline points in winter) for sweeping glacier views.",
            "afternoon": "Pause at scenic mountain hairpin bends for hot noodles and chai overlooking deep pine canyons.",
            "evening": "Spend a calm evening resting sore legs back in town.",
            "food": "Himachali Dham thali",
        },
        {
            "title": "Naggar Castle Heritage & Jana Waterfall",
            "zone": "Naggar – Kullu Left Bank",
            "spot": "Naggar Castle & Jana Falls",
            "morning": "Drive along the serene left bank of the Beas to historic wood-and-stone Naggar Castle and Nicholas Roerich Art Gallery.",
            "afternoon": "Continue up pine trails to Jana Waterfall and enjoy rustic local Makki ki Roti with Siddu at village stalls.",
            "evening": "Watch dusk light paint snow peaks orange from your balcony.",
            "food": "Makki ki Roti, Sarson Saag & local Siddu",
        },
        {
            "title": "Beas River Rafting & Manikaran Springs",
            "zone": "Kullu & Parvati Valley",
            "spot": "Kullu Rafting & Manikaran Sahib",
            "morning": "Enjoy thrilling white-water rafting along the Beas rapids near Babeli/Kullu and visit authentic Kullu shawl handloom weavers.",
            "afternoon": "Detour toward Parvati Valley to witness natural geothermal springs and langar hospitality at Manikaran Sahib.",
            "evening": "Return to Manali for final valley vistas.",
            "food": "Babru & warm Himalayan bakery pastries",
        },
        {
            "title": "Vashisht Hot Springs, Shopping & Departure",
            "zone": "Vashisht & Mall Road",
            "spot": "Vashisht Temple & Mall Road",
            "morning": "Visit peaceful stone shrines and natural hot springs at Vashisht Village (plus short trail toward Jogini Falls viewpoint).",
            "afternoon": "Browse Mall Road for Kullu woollens, apricots, and mountain honey before checking out.",
            "evening": "Board your overnight Volvo bus or return drive back home.",
            "food": "Mountain apple pie & ginger coffee",
        },
    ],
    "jaipur": [
        {
            "title": "Arrival, Patrika Gate & Albert Hall Evening",
            "zone": "New Pink City Promenade",
            "spot": "Albert Hall Museum & Patrika Gate",
            "morning": "Arrive in Jaipur, check in to your heritage haveli or hotel, and refresh.",
            "afternoon": "Admire painted symmetry at Patrika Gate and enjoy Rajasthani Pyaaz Kachori with Masala Chai.",
            "evening": "Watch Indo-Saracenic Albert Hall Museum light up at dusk inside Ram Niwas Garden.",
            "food": "Pyaaz Kachori & Masala Chai",
        },
        {
            "title": "Amber Fort, Panna Meena Kund & Jal Mahal",
            "zone": "Amer Foothills",
            "spot": "Amber Fort & Jal Mahal",
            "morning": "Arrive early at hilltop Amber Fort to explore Sheesh Mahal (Mirror Palace), royal courtyards, and stepwell Panna Meena ka Kund.",
            "afternoon": "Walk past the imposing ramparts of Jaigarh Fort overlooking Aravalli valleys.",
            "evening": "Stop by Jal Mahal sitting calmly on Man Sagar Lake at sunset followed by Dal Baati Churma dinner.",
            "food": "Traditional Dal Baati Churma",
        },
        {
            "title": "Hawa Mahal, City Palace & Jantar Mantar",
            "zone": "Old Walled Pink City",
            "spot": "Hawa Mahal & City Palace",
            "morning": "Photograph golden morning light illuminating Hawa Mahal's 953 honeycomb jharokhas before walking to UNESCO Jantar Mantar.",
            "afternoon": "Explore City Palace's grand Chandra Mahal courtyards, Pitam Niwas Chowk, and royal textile galleries.",
            "evening": "Sip lassi in earthen kulhads along MI Road and stroll illuminated Pink City arches.",
            "food": "Lassi at MI Road & Ghevar",
        },
        {
            "title": "Nahargarh Fort Sunset & Old Bazaars",
            "zone": "Bazaar & Aravalli Ridge",
            "spot": "Nahargarh Fort & Johari Bazaar",
            "morning": "Stroll colorful Johari and Tripolia Bazaars known for Lac bangles, block-printed textiles, and Kundan crafts.",
            "afternoon": "Browse leather mojris and Jaipuri quilts in Bapu Bazaar after a traditional Rajasthani thali lunch.",
            "evening": "Drive up Aravalli ridges to Nahargarh Fort for sweeping sunset views over the entire Pink City.",
            "food": "Authentic Rajasthani Thali & Mawa Kachori",
        },
        {
            "title": "Galta Ji Temple, Sisodia Rani Garden & Crafts",
            "zone": "Eastern Jaipur Hills",
            "spot": "Galta Ji & Sisodia Rani Garden",
            "morning": "Visit serene Galta Ji heritage water-pavilion temple tucked inside rocky eastern Aravalli hills.",
            "afternoon": "Stroll terraced Mughal-Rajput fountains at Sisodia Rani Garden and Sanganer hand-block printing studios.",
            "evening": "Optional cultural village evening with folk puppetry and dinner.",
            "food": "Laal Maas or Gatte ki Sabzi with Bajra Roti",
        },
        {
            "title": "Birla Mandir, Jawahar Circle & Departure",
            "zone": "South Jaipur & Transit",
            "spot": "Birla Mandir & Jawahar Circle",
            "morning": "Visit gleaming white-marble Birla Mandir below Moti Dungri hills and enjoy a relaxed breakfast.",
            "afternoon": "Pick up Rajasthani spices and handicrafts, pack your bags, and check out.",
            "evening": "Head to Jaipur Junction or airport for your journey home.",
            "food": "Mirchi Bada & sweet Jalebi",
        },
    ],
    "mumbai": [
        {
            "title": "Colaba, Gateway of India & Marine Drive",
            "zone": "South Mumbai Waterfront",
            "spot": "Gateway of India & Marine Drive",
            "morning": "Arrive in Mumbai, check in, and grab an iconic Vada Pav or Irani bakery bun maska breakfast.",
            "afternoon": "Visit the monumental Gateway of India, explore Taj Mahal Palace promenade, and browse Kala Ghoda art galleries.",
            "evening": "Join locals along Marine Drive (Queen's Necklace) as harbour breezes cool the sunset promenade.",
            "food": "Vada Pav, Bun Maska & Irani Chai",
        },
        {
            "title": "Elephanta Caves & Victorian Fort Heritage",
            "zone": "Mumbai Harbour & Fort",
            "spot": "Elephanta Caves & CSMT",
            "morning": "Board the harbour ferry from Gateway of India to UNESCO rock-cut Elephanta Caves on Gharapuri Island.",
            "afternoon": "Return to Fort District to admire UNESCO Victorian Gothic architecture at Chhatrapati Shivaji Maharaj Terminus and Horniman Circle.",
            "evening": "Walk Colaba Causeway street stalls and try Pav Bhaji dinner.",
            "food": "Buttery Mumbai Pav Bhaji",
        },
        {
            "title": "Haji Ali, Worli Sea Face & Bandra Promenade",
            "zone": "Central & Western Suburbs",
            "spot": "Haji Ali Dargah & Bandra Bandstand",
            "morning": "Walk the tidal causeway to gleaming white Haji Ali Dargah (check tide timings) and visit serene Siddhivinayak Temple.",
            "afternoon": "Cross the Bandra–Worli Sea Link into chic Bandra lanes dotted with street-art murals and heritage cottages.",
            "evening": "Watch sunset from Bandra Bandstand & Mount Mary steps before visiting Juhu Beach for Bhel Puri.",
            "food": "Juhu Bhel Puri, Sev Puri & Bombay Sandwich",
        },
        {
            "title": "Sanjay Gandhi National Park, Shopping & Departure",
            "zone": "North Greens & Transit",
            "spot": "Sanjay Gandhi National Park / Crawford Market",
            "morning": "Visit leafy Sanjay Gandhi National Park & ancient Kanheri Buddhist Caves (or shop bustling Crawford Market in South Mumbai).",
            "afternoon": "Enjoy a final Maharashtrian or coastal meal, collect souvenirs, and check out.",
            "evening": "Transfer to Chhatrapati Shivaji Maharaj airport or rail terminus for departure.",
            "food": "Keema Pav or Kanda Poha & coastal curry",
        },
    ],
    "delhi": [
        {
            "title": "Arrival, India Gate & Kartavya Path",
            "zone": "Lutyens' Central Delhi",
            "spot": "India Gate & Connaught Place",
            "morning": "Arrive in New Delhi, check in to your stay, and refresh.",
            "afternoon": "Visit Connaught Place's colonnaded circles for coffee and North Indian lunch.",
            "evening": "Stroll beneath glowing floodlights along Kartavya Path and India Gate before tasting Old Delhi chaat.",
            "food": "Aloo Tikki Chaat & Dahi Bhalla",
        },
        {
            "title": "Old Delhi Mughal Trail & Chandni Chowk",
            "zone": "Shahjahanabad (Old Delhi)",
            "spot": "Red Fort & Chandni Chowk",
            "morning": "Explore majestic sandstone Red Fort (Lal Qila) and sweeping marble courtyards of Jama Masjid.",
            "afternoon": "Take a heritage cycle-rickshaw through aromatic Khari Baoli spice market and dine at Paranthe Wali Gali.",
            "evening": "Visit tranquil Raj Ghat riverside memorials as city bustle winds down.",
            "food": "Stuffed Parathas, Jalebi & Chole Bhature",
        },
        {
            "title": "Humayun's Tomb, Lodhi Gardens & Hauz Khas",
            "zone": "South & Central Heritage",
            "spot": "Humayun's Tomb & Lodhi Art District",
            "morning": "Walk the symmetrical Persian charbagh gardens of UNESCO Humayun's Tomb in calm morning sun.",
            "afternoon": "Relax beneath medieval domes in Lodhi Gardens and photograph colourful street murals across Lodhi Art District.",
            "evening": "Explore Hauz Khas medieval reservoir, art boutiques, and vibrant rooftop cafés.",
            "food": "Butter Chicken / Paneer Tikka & Kebabs",
        },
        {
            "title": "Qutub Minar, Lotus Temple & Akshardham",
            "zone": "Mehrauli & East Yamuna",
            "spot": "Qutub Minar & Lotus Temple",
            "morning": "Marvel at towering UNESCO Qutub Minar and the rust-proof Iron Pillar in historic Mehrauli Complex.",
            "afternoon": "Experience serene quiet inside the lotus-shaped Bahá'í House of Worship (Lotus Temple).",
            "evening": "Visit grand sandstone Akshardham Temple courtyard and fountain show (closed Mondays).",
            "food": "Rajma Chawal & North Indian Thali",
        },
        {
            "title": "Dilli Haat Crafts, Janpath & Departure",
            "zone": "INA Markets & Transit",
            "spot": "Dilli Haat & Janpath Market",
            "morning": "Enjoy classic Chole Bhature breakfast and visit serene Agrasen ki Baoli stepwell.",
            "afternoon": "Shop Indian handicrafts and taste state specialties at open-air Dilli Haat (INA) before checking out.",
            "evening": "Head to New Delhi station or IGI Airport via Delhi Metro for departure.",
            "food": "Regional snacks at Dilli Haat",
        },
    ],
    "bengaluru": [
        {
            "title": "Cubbon Park, MG Road & Filter Coffee",
            "zone": "Central Garden District",
            "spot": "Cubbon Park & Church Street",
            "morning": "Arrive in Bengaluru, check in, and enjoy crispy Masala Dosa with frothy South Indian Filter Coffee.",
            "afternoon": "Walk through lush bamboo groves of Cubbon Park alongside stately red Vidhana Soudha & Attara Kacheri.",
            "evening": "Browse indie bookstores and lively cafés along Church Street & MG Road.",
            "food": "Crispy Masala Dosa & Filter Coffee",
        },
        {
            "title": "Lalbagh Botanical Garden & Heritage Core",
            "zone": "South Bengaluru",
            "spot": "Lalbagh & Tipu Sultan Palace",
            "morning": "Stroll glasshouse gardens, centuries-old trees, and Peninsular Gneiss rock at Lalbagh Botanical Garden.",
            "afternoon": "Tour intricately carved teak pillars of Tipu Sultan's Summer Palace and KR Flower Market nearby.",
            "evening": "Try hot Bisi Bele Bath and Kesari Bath at a classic Basavanagudi darshini.",
            "food": "Bisi Bele Bath & Vidyarthi Bhavan Dosa",
        },
        {
            "title": "Nandi Hills Sunrise & Bangalore Palace",
            "zone": "North Hills & Palace Grounds",
            "spot": "Nandi Hills & Bangalore Palace",
            "morning": "Leave before dawn for Nandi Hills (~60 km north) to watch golden clouds drift below ancient hill fort walls.",
            "afternoon": "Return into the city to tour Tudor-style Bangalore Palace interiors and shaded lawns.",
            "evening": "Enjoy Bengaluru's craft food scene in Indiranagar.",
            "food": "Idli, Vada & Chow Chow Bath",
        },
        {
            "title": "Commercial Street Shopping & Departure",
            "zone": "Cantonment Markets",
            "spot": "Commercial Street & Sankey Tank",
            "morning": "Enjoy a relaxed lakeside morning walk at Sankey Tank or Ulsoor Lake.",
            "afternoon": "Pick up Mysore silk, sandalwood crafts, and filter-coffee powder on Commercial Street before checkout.",
            "evening": "Board your return train, bus, or Vayu Vajra airport transfer home.",
            "food": "Ragi Mudde meal or South Indian Filter Kaapi",
        },
    ],
    "ooty": [
        {
            "title": "Arrival, Ooty Lake & Charing Cross",
            "zone": "Ooty Town Basin",
            "spot": "Ooty Lake & Mall Promenade",
            "morning": "Arrive in the misty Nilgiri hills, check in, and breathe cool eucalyptus air.",
            "afternoon": "Enjoy paddle-boating on scenic Ooty Lake and sip freshly brewed Nilgiri tea.",
            "evening": "Walk Charing Cross Market for homemade fudge and dark chocolates.",
            "food": "Nilgiri Tea & Homemade Chocolates",
        },
        {
            "title": "Botanical Gardens & Doddabetta Peak",
            "zone": "Central & Highest Nilgiri Ridge",
            "spot": "Ooty Botanical Gardens & Doddabetta Peak",
            "morning": "Wander terraced flower beds, ancient fossilized tree trunks, and fern houses at Government Botanical Gardens.",
            "afternoon": "Ascend to Doddabetta Peak (2,637 m) for misty views across Nilgiri blue mountains, stopping by the Tea Factory nearby.",
            "evening": "Cozy up over spicy Chettinad or hot South Indian dinner.",
            "food": "Crispy Varkey biscuits & Chettinad Curry",
        },
        {
            "title": "Nilgiri Heritage Toy Train & Coonoor",
            "zone": "Coonoor Tea Valleys",
            "spot": "Nilgiri Mountain Railway & Sim's Park",
            "morning": "Ride the UNESCO Nilgiri Mountain Railway toy train winding past tunnels and emerald tea estates down to Coonoor.",
            "afternoon": "Explore Coonoor's botanical Sim's Park, Dolphin's Nose cliff viewpoint, and Highfield Tea Estate.",
            "evening": "Return to Ooty before dusk mist thickens.",
            "food": "High-grown Nilgiri Orthodox Tea & Pepper Chicken/Paneer",
        },
        {
            "title": "Pykara Waterfalls, Pine Forest & Departure",
            "zone": "Pykara Valley Route",
            "spot": "Pykara Falls & Pine Forest",
            "morning": "Drive along rolling Wenlock Downs grasslands to tall Pine Forest trails and scenic Pykara Falls & Lake.",
            "afternoon": "Collect eucalyptus oil, spices, and tea tins in town before checkout.",
            "evening": "Descend picturesque ghat hairpin bends toward Mettupalayam or Coimbatore for departure.",
            "food": "Hot South Indian Thali & local snacks",
        },
    ],
    "darjeeling": [
        {
            "title": "Arrival, Mall Road & Chowrasta",
            "zone": "Darjeeling Ridge",
            "spot": "Chowrasta Mall & Observatory Hill",
            "morning": "Arrive in misty Darjeeling hills, check in, and savour first-flush Darjeeling tea.",
            "afternoon": "Walk peaceful vehicle-free Chowrasta Mall and browse historic Himalayan bookshops.",
            "evening": "Listen to prayer bells near Observatory Hill before trying steaming momos at Glenary's or Kunga.",
            "food": "Steamed Himalayan Momos & Darjeeling First Flush Tea",
        },
        {
            "title": "Tiger Hill Sunrise, Batasia Loop & Toy Train",
            "zone": "Ghoom & Tiger Hill",
            "spot": "Tiger Hill & Batasia Loop",
            "morning": "Wake early for Tiger Hill sunrise casting rose-gold light over Mount Kangchenjunga, stopping by Batasia Loop and Ghoom Monastery.",
            "afternoon": "Take a scenic joyride aboard the UNESCO Darjeeling Himalayan Railway steam toy train.",
            "evening": "Warm up with piping hot bowls of Thukpa noodle soup.",
            "food": "Tibetan Thukpa & Sel Roti",
        },
        {
            "title": "Happy Valley Tea Estate & Himalayan Zoo",
            "zone": "Lebong Valley & Birch Hill",
            "spot": "Happy Valley Tea Estate & Padmaja Naidu Zoo",
            "morning": "Tour Happy Valley Tea Estate slopes to see plucking and tasting rooms perched amid mountain fog.",
            "afternoon": "Visit Padmaja Naidu Himalayan Zoological Park (snow leopards & red pandas) and the Himalayan Mountaineering Institute.",
            "evening": "Enjoy quiet valley views from Peace Pagoda.",
            "food": "Churpee soup & Aloo Dum",
        },
        {
            "title": "Mirik Lake / Kalimpong Excursion & Departure",
            "zone": "Tea Gardens & Transit",
            "spot": "Mirik Lake / Tea Shops",
            "morning": "Enjoy breakfast overlooking Kangchenjunga peaks and optionally detour via tranquil Mirik Sumendu Lake pine banks.",
            "afternoon": "Pick up sealed tins of authentic Darjeeling whole-leaf tea and woollens before checking out.",
            "evening": "Head downhill toward New Jalpaiguri (NJP) or Bagdogra Airport.",
            "food": "Mountain bakery breakfast & Darjeeling Tea",
        },
    ],
    "kashmir": [
        {
            "title": "Srinagar Arrival & Dal Lake Shikara",
            "zone": "Srinagar Waterfront",
            "spot": "Dal Lake Shikara & Houseboats",
            "morning": "Arrive in Srinagar, check in to a traditional cedar houseboat or lakefront hotel.",
            "afternoon": "Sip aromatic saffron-almond Kahwa tea gazing across mirror-still waters.",
            "evening": "Glide across Dal Lake in a cushioned wooden shikara past floating markets and golden Zabarwan ridges.",
            "food": "Saffron Kahwa & Kashmiri Rogan Josh",
        },
        {
            "title": "Srinagar Mughal Gardens & Old City",
            "zone": "Zabarwan Foothills",
            "spot": "Nishat Bagh, Shalimar Bagh & Shankaracharya",
            "morning": "Climb to hillside Shankaracharya Temple for panoramic lake and river vistas over Srinagar.",
            "afternoon": "Walk terraced fountains, chinar trees, and blooming lawns of Nishat Bagh and Shalimar Bagh Mughal Gardens.",
            "evening": "Browse Kashmiri pashmina, walnut wood, and saffron stalls near Boulevard Road.",
            "food": "Yakhni Pulao & Sheermal flatbread",
        },
        {
            "title": "Gulmarg Gondola & Alpine Meadows",
            "zone": "Pir Panjal (Gulmarg)",
            "spot": "Gulmarg Gondola (Phase 1 & 2)",
            "morning": "Drive up pine-lined roads to Gulmarg, the Meadow of Flowers (~50 km from Srinagar).",
            "afternoon": "Ride the Gulmarg Gondola cable car up to Kongdoori and Apharwat snow slopes for crisp alpine panoramas.",
            "evening": "Return to Srinagar for warm Kashmiri Dum Aloo dinner.",
            "food": "Kashmiri Dum Aloo & Nadru Yakhni",
        },
        {
            "title": "Pahalgam Pine Valleys & Betaab Valley",
            "zone": "Lidder River Valley",
            "spot": "Pahalgam, Betaab & Aru Valley",
            "morning": "Journey past golden Pampore saffron fields to emerald Lidder River banks in Pahalgam.",
            "afternoon": "Explore scenic Betaab Valley and peaceful pasturelands of Aru Valley framed by snow mountains.",
            "evening": "Relax beside rushing mountain streams or return to your Srinagar base.",
            "food": "Seekh Kebabs & hot Noon Chai (pink salted tea)",
        },
        {
            "title": "Sonamarg Meadow of Gold / Departure",
            "zone": "Sindh Valley / Airport Corridor",
            "spot": "Sonamarg Thajiwas Glacier / Floating Market",
            "morning": "Experience dawn Floating Vegetable Market on Dal Lake (or extend with a scenic day excursion toward Sonamarg meadows).",
            "afternoon": "Shop for authentic Pampore saffron and dried fruits before packing up and checking out.",
            "evening": "Transfer to Srinagar Airport (SXR) for your journey home.",
            "food": "Kashmiri Wazwan feast & Kahwa",
        },
    ],
    "hyderabad": [
        {
            "title": "Arrival & Hussain Sagar Lakefront",
            "zone": "Necklace Road & Central Hyderabad",
            "spot": "Hussain Sagar Lake & Birla Mandir",
            "morning": "Arrive in Hyderabad, check in, and refresh.",
            "afternoon": "Visit hill-perched white marble Birla Mandir overlooking central Hyderabad.",
            "evening": "Stroll Necklace Road promenade by Hussain Sagar Lake and sample classic Irani Chai with Osmania biscuits.",
            "food": "Irani Chai & Osmania Biscuits",
        },
        {
            "title": "Charminar, Laad Bazaar & Chowmahalla",
            "zone": "Old City Heritage Quarter",
            "spot": "Charminar & Chowmahalla Palace",
            "morning": "Explore iconic four-minaret Charminar and nearby Mecca Masjid in brisk morning hours.",
            "afternoon": "Tour opulent chandeliers and Nizam courtyards of Chowmahalla Palace before savouring world-famous Hyderabadi Dum Biryani.",
            "evening": "Browse glittering pearl and lac-bangle lanes along Laad Bazaar.",
            "food": "Hyderabadi Dum Biryani & Double Ka Meetha",
        },
        {
            "title": "Golconda Fort, Qutb Shahi Tombs & Departure",
            "zone": "West Heritage Corridor",
            "spot": "Golconda Fort & Qutb Shahi Tombs",
            "morning": "Climb historic granite bastions of Golconda Fort to test its famed acoustic clap-portico and hill views.",
            "afternoon": "Visit nearby serene Qutb Shahi Tombs gardens, buy authentic Karachi bakery biscuits/spices, and check out.",
            "evening": "Depart Hyderabad via Secunderabad/Hyderabad Rail or RGIA Airport.",
            "food": "Haleem (seasonal) or Mirchi ka Salan & Biryani",
        },
    ],
    "chennai": [
        {
            "title": "Mylapore Heritage & Marina Beach Sunset",
            "zone": "Mylapore & Coastal Marina",
            "spot": "Kapaleeshwarar Temple & Marina Beach",
            "morning": "Arrive in Chennai, check in, and enjoy soft Idli, Medu Vada & piping hot Filter Kaapi.",
            "afternoon": "Explore colourful Dravidian gopurams around Kapaleeshwarar Temple and timeless Santhome Basilica nearby.",
            "evening": "Walk sprawling Marina Beach at dusk and snack on spicy beach Sundal.",
            "food": "Idli, Sambar, Filter Kaapi & Beach Sundal",
        },
        {
            "title": "Mahabalipuram Coastal Sculptures Excursion",
            "zone": "East Coast Road (ECR)",
            "spot": "Mahabalipuram Shore Temple & Pancha Rathas",
            "morning": "Drive along scenic East Coast Road to UNESCO stone carvings of Mahabalipuram (Shore Temple, Arjuna's Penance).",
            "afternoon": "Explore monolithic Pancha Rathas and DakshinaChitra living heritage crafts museum en route back.",
            "evening": "Enjoy traditional Chettinad dinner in Chennai.",
            "food": "Chettinad Banana-Leaf Meal",
        },
        {
            "title": "Fort St. George, T. Nagar Shopping & Departure",
            "zone": "Central Fort & Bazaar",
            "spot": "Fort St. George & Pondy Bazaar",
            "morning": "Visit historic Fort St. George Museum or Government Museum Egmore bronze galleries.",
            "afternoon": "Pick up Kanchipuram silk or South Indian filter coffee blends around T. Nagar before checkout.",
            "evening": "Depart from Chennai Central or MAA Airport.",
            "food": "Crispy Pesarattu / Ghee Roast Dosa",
        },
    ],
}

# Supplementary slow-travel modules when requested trip duration exceeds curated zone count
EXTENDED_DISCOVERY_THEMES: list[dict[str, str]] = [
    {
        "title": "Offbeat Neighbourhood & Scenic Sunrise Trail",
        "morning": "Wake early for a quiet sunrise viewpoint photography walk away from the busiest tourist hubs.",
        "afternoon": "Seek out an artisanal café or family-run local eatery for an unhurried regional lunch.",
        "evening": "Spend a relaxed evening journaling, exploring local bookstores, and resting.",
    },
    {
        "title": "Countryside / Heritage Village Excursion",
        "morning": "Take a scenic half-day excursion to calm countryside villages or nature trails just outside main town.",
        "afternoon": "Interact with local craft cooperatives and savour farm-fresh regional snacks.",
        "evening": "Return for twilight views and an early dinner at a popular neighbourhood restaurant.",
    },
    {
        "title": "Wellness, Local Markets & Leisure Day",
        "morning": "Sleep in slightly, enjoy a long local breakfast, and take a gentle heritage park stroll.",
        "afternoon": "Revisit your favourite bazaar or scenic corner for unhurried souvenir browsing and street food.",
        "evening": "Enjoy a celebratory dinner featuring signature local cuisine.",
    },
]

# Real regional attractions used on extended 8–30 day itineraries.
EXTENDED_REGIONAL_ATTRACTIONS: dict[str, list[tuple[str, str, str]]] = {
    "shimla": [
        ("Chail Palace", "Historic hill palace surrounded by deodar forests (~44 km from Shimla).", "3 hrs"),
        ("Narkanda", "High-ridge orchard town offering sweeping Hatu Peak Himalayan views.", "4 hrs"),
        ("Tattapani, Himachal Pradesh", "Peaceful riverside hot-water springs along the Sutlej river.", "3.5 hrs"),
        ("Tara Devi Temple, Shimla", "Tranquil hilltop temple overlooking Shimla pine valleys.", "2 hrs"),
        ("Kali Bari Temple, Shimla", "Historic hillside temple near Mall Road offering quiet morning darshan.", "1.5 hrs"),
        ("Annandale, Shimla", "Lush flat meadow surrounded by tall oak and cedar trees.", "2 hrs"),
        ("Solan, Himachal Pradesh", "Verdant valley town famous for Shoolini shrine and heritage monasteries nearby.", "3.5 hrs"),
        ("Sankat Mochan Temple, Shimla", "Serene temple complex set against misty hills on the Kalka–Shimla route.", "1.5 hrs"),
    ],
    "goa": [
        ("Palolem Beach", "Crescent cove palm beach ideal for kayaking and quiet coastal walks.", "3 hrs"),
        ("Arambol Beach", "Laid-back northern cliff and lagoon beach known for sunset drum circles.", "3 hrs"),
        ("Reis Magos Fort", "Restored riverside fortress facing Panaji harbour across the Mandovi.", "2 hrs"),
        ("Divar Island", "Quiet Mandovi river island of mango orchards, ferry crossings, and old chapels.", "3 hrs"),
        ("Tambdi Surla Mahadev Temple", "12th-century basalt Kadamba temple tucked deep in Bhagwan Mahaveer reserve.", "3 hrs"),
        ("Morjim Beach", "Wide sandy shoreline famed for Olive Ridley turtle nesting conservation.", "2.5 hrs"),
        ("Miramar Beach, Goa", "Breezy golden beach close to Panaji waterfront.", "2 hrs"),
        ("Se Cathedral, Goa", "Monumental 16th-century UNESCO cathedral inside Old Goa.", "1.5 hrs"),
    ],
    "kerala": [
        ("Athirappilly Falls", "Majestic 80-foot Chalakudy river cascade framed by Sholayar rainforest.", "3.5 hrs"),
        ("Kumarakom Bird Sanctuary", "Verdant Vembanad lakeshore mangrove haven for migratory birds.", "2.5 hrs"),
        ("Wayanad", "Misty Western Ghats spice hills, prehistoric Edakkal caves, and forest ridges.", "4 hrs"),
        ("Bekal Fort", "Dramatic seaside red-laterite fort overlooking Malabar waves in Kasaragod.", "3 hrs"),
        ("Vagamon", "Rolling pine valleys and emerald meadow hills in central Kerala.", "3.5 hrs"),
        ("Poovar Island", "Tranquil estuary where Neyyar river waters meet golden coastal sandbars.", "3 hrs"),
        ("Marari Beach", "Quiet palm-fringed fisherman shoreline near Alappuzha.", "2.5 hrs"),
        ("Thrissur", "Kerala's cultural heartland known for Vadakkunnathan Temple and arts.", "3 hrs"),
    ],
    "manali": [
        ("Kasol", "Riverside pine village along rushing Parvati waters in Kullu district.", "3.5 hrs"),
        ("Prashar Lake", "High-altitude alpine meadow lake with a pagoda-style mountain shrine.", "4.5 hrs"),
        ("Great Himalayan National Park", "UNESCO alpine biosphere rich in glacial valleys and forest trails in Tirthan.", "4 hrs"),
        ("Tirthan Valley", "Quiet Himalayan trout valley ideal for slow riverside exploration.", "4 hrs"),
        ("Manu Temple, Manali", "Traditional wooden temple in peaceful upper Old Manali.", "1.5 hrs"),
        ("Jagatsukh", "Ancient Kullu kingdom capital featuring stone Shiva shrines near Manali.", "2 hrs"),
        ("Van Vihar, Manali", "Shaded deodar park beside the Beas river near Mall Road.", "1.5 hrs"),
        ("Pandoh Dam", "Turquoise Beas river reservoir nestled between Kullu–Mandi gorges.", "2 hrs"),
    ],
    "jaipur": [
        ("Abhaneri", "Famous Chand Baori geometric stepwell (~95 km east of Jaipur).", "4 hrs"),
        ("Amer, Jaipur", "Historic Rajput hill town famed for stepwells and temple ruins.", "3 hrs"),
        ("Chokhi Dhani, Jaipur", "Traditional Rajasthani cultural village showcasing folk arts and thali.", "3.5 hrs"),
        ("Rambagh Palace, Jaipur", "Historic royal palace gardens in central Jaipur.", "2 hrs"),
        ("Sambhar Salt Lake", "India's largest inland saline lake hosting winter flamingos.", "4 hrs"),
        ("Ranthambore National Park", "Famous Aravalli–Vindhya wildlife reserve reachable on an overnight extension.", "5 hrs"),
    ],
}

_ITINERARY_BAD_INPUTS = {
    "test", "none", "null", "undefined", "asdf", "qwerty", "xxx", "abc", "xyz",
    "unknown", "invalid", "fake", "anywhere", "somewhere", "nothing", "n/a", "na",
}


def estimate_shared_itinerary_costs(
    dest_obj: dict[str, Any] | None,
    dest_name: str,
    days: int,
    travelers: int,
    user_budget: int | None,
    has_origin: bool,
) -> dict[str, Any]:
    is_intl = (
        (dest_obj and dest_obj["scope"] == "international")
        or any(h in dest_name.lower() for h in INTERNATIONAL_HINTS)
    )
    base_daily = dest_obj["daily_cost_inr"] if dest_obj else (9500 if is_intl else 2600)

    if user_budget:
        budget_per_person_day = user_budget / max(1, travelers * days)
        if budget_per_person_day < base_daily * 0.85:
            tier_scale = 0.65
            budget_tier = "budget"
        elif budget_per_person_day > base_daily * 1.45:
            tier_scale = 1.25
            budget_tier = "premium"
        else:
            tier_scale = 0.95
            budget_tier = "balanced"
    else:
        tier_scale = 0.95
        budget_tier = "balanced"

    nights = max(1, days - 1) if days > 1 else 1
    rooms = math.ceil(travelers / 2)

    if is_intl:
        transit_per_person = round(24000 * tier_scale)
    else:
        transit_per_person = round((2600 if has_origin else 2000) * tier_scale)

    transport_est = transit_per_person * travelers
    accommodation_est = round(max(750, base_daily * 0.45 * tier_scale) * rooms * nights)
    food_est = round(max(450, base_daily * 0.28 * tier_scale) * travelers * days)
    local_activities_est = round(max(350, base_daily * 0.22 * tier_scale) * travelers * days)

    total_est = transport_est + accommodation_est + food_est + local_activities_est
    min_practical = round((850 if not is_intl else 6500) * travelers * days + (1500 if not is_intl else 20000) * travelers)

    return {
        "transport": transport_est,
        "accommodation": accommodation_est,
        "food": food_est,
        "local_and_activities": local_activities_est,
        "total": total_est,
        "min_practical": min_practical,
        "budget_tier": budget_tier,
        "is_tight": bool(user_budget and user_budget < total_est),
        "is_unrealistic": bool(user_budget and user_budget < min_practical * 0.75),
    }


def _select_day_modules_for_duration(
    dest_name: str,
    dest_obj: dict[str, Any] | None,
    days: int,
    origin: str | None,
    travelers: int,
    budget: int | None,
    costs: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build `days` unique, destination-specific day plans with zero repeated daily schedules."""
    dest_id = dest_obj["id"] if dest_obj else ""
    curated_zones = DESTINATION_DAY_MODULES.get(dest_id)

    # For curated DESTINATIONS that don't yet have an explicit entry in DESTINATION_DAY_MODULES,
    # synthesize distinct zone cards cleanly from their curated attractions & local_food list.
    if not curated_zones and dest_obj:
        attrs = list(dest_obj.get("attractions") or [])
        foods = list(dest_obj.get("local_food") or ["Local Cuisine"])
        synthesized: list[dict[str, str]] = []
        if attrs:
            synthesized.append({
                "title": f"Arrival & {attrs[0]}",
                "zone": f"{dest_name} Central Hub",
                "spot": attrs[0],
                "morning": f"Arrive in {dest_name}" + (f" from {origin}" if origin else "") + " and check in to your stay.",
                "afternoon": f"Enjoy a relaxed welcome lunch featuring {foods[0]} and stroll nearby streets.",
                "evening": f"Take a golden-hour orientation walk around {attrs[0]} and unwind.",
                "food": foods[0],
            })
            for idx, attr in enumerate(attrs[1:-1], start=1):
                dish = foods[idx % len(foods)]
                synthesized.append({
                    "title": f"Explore {attr}",
                    "zone": attr,
                    "spot": attr,
                    "morning": f"Visit {attr} early to beat crowds and take in the scenery.",
                    "afternoon": f"Savour a regional meal highlighting {dish} at a nearby local spot.",
                    "evening": f"Explore nearby markets, scenic viewpoints, or relaxed cafés around {attr}.",
                    "food": dish,
                })
            last_attr = attrs[-1] if len(attrs) > 1 else attrs[0]
            last_dish = foods[-1]
            synthesized.append({
                "title": f"{last_attr}, Shopping & Departure",
                "zone": f"{dest_name} Markets & Transit",
                "spot": last_attr,
                "morning": f"Enjoy breakfast with {last_dish} and visit {last_attr} for final sightseeing.",
                "afternoon": f"Pick up authentic local souvenirs in {dest_name}, pack up, and check out.",
                "evening": f"Depart {dest_name}" + (f" back toward {origin}" if origin else "") + ".",
                "food": last_dish,
            })
        curated_zones = synthesized

    # Generic real-city fallback (still distinct every single day!)
    if not curated_zones:
        curated_zones = [
            {
                "title": f"Arrival & {dest_name} Historic Core",
                "zone": "Old Town / Central Quarter",
                "spot": f"{dest_name} Central Landmarks",
                "morning": f"Arrive in {dest_name}" + (f" from {origin}" if origin else "") + " and check in to your stay.",
                "afternoon": f"Take an orientation walk through {dest_name}'s historic core and sample signature regional cuisine.",
                "evening": f"Enjoy a sunset promenade along central plazas or waterfront areas in {dest_name}.",
                "food": f"Signature regional thali or platter in {dest_name}",
            },
            {
                "title": f"{dest_name} Cultural Museums & Heritage",
                "zone": "Heritage & Arts District",
                "spot": f"{dest_name} Museums & Monuments",
                "morning": f"Tour major heritage monuments and cultural museums in {dest_name}.",
                "afternoon": f"Dine at a popular neighbourhood eatery and stroll shaded boulevards or artisan studios.",
                "evening": f"Catch evening cultural performances or heritage architecture lighting in {dest_name}.",
                "food": f"Popular regional street snacks in {dest_name}",
            },
            {
                "title": f"Parks, Gardens & Scenic Viewpoints",
                "zone": "Green Belt & Viewpoints",
                "spot": f"{dest_name} Parks & Nature Spots",
                "morning": f"Spend morning hours amid {dest_name}'s prominent botanical gardens, lakes, or hilltop viewpoints.",
                "afternoon": f"Relax at a scenic café overlooking greenery and try local afternoon refreshments.",
                "evening": f"Take a gentle sunset walk and explore relaxed residential dining spots.",
                "food": f"Local coffee/tea & café specialties",
            },
            {
                "title": f"Half-Day Regional Excursion near {dest_name}",
                "zone": "Scenic Outskirts",
                "spot": f"Outskirts Day Trip from {dest_name}",
                "morning": f"Head out on a short scenic excursion to nearby waterfalls, temples, forts, or nature hills around {dest_name}.",
                "afternoon": f"Enjoy a countryside or highway lunch before touring secondary viewpoints.",
                "evening": f"Return to {dest_name} by evening for rest and warm comfort food.",
                "food": f"Traditional countryside specialties",
            },
            {
                "title": f"Local Bazaars, Food Trail & Departure",
                "zone": "Main Bazaar & Transit Hub",
                "spot": f"{dest_name} Main Market",
                "morning": f"Enjoy a hearty breakfast and browse local handicraft markets around {dest_name}.",
                "afternoon": f"Pick up regional sweets and souvenirs before packing up and checking out.",
                "evening": f"Depart {dest_name}" + (f" back to {origin}" if origin else "") + ".",
                "food": f"Traditional sweets & farewell lunch in {dest_name}",
            },
        ]

    tier = costs["budget_tier"]
    tier_note = (
        "Budget-Smart tip: Use public buses/metro or shared transport and eat at bustling local eateries."
        if tier == "budget"
        else (
            "Premium option: Hire a private day cab and reserve a curated regional dining spot."
            if tier == "premium"
            else "Balanced pace: Mix local transit for city sights with a hired cab for outstation hills/excursions."
        )
    )

    total_planned_budget = int(budget) if budget else int(costs["total"])
    # Daily budget indicator keeps non-transit days grounded in user budget or realistic estimate
    per_day_target = round(total_planned_budget / max(1, days))
    per_day_activity_food = round((costs["food"] + costs["local_and_activities"]) / max(1, days))

    selected_modules: list[dict[str, str]] = []
    if days == 1:
        first = curated_zones[0]
        last = curated_zones[-1]
        selected_modules.append({
            "title": f"1-Day {dest_name} Highlights",
            "zone": first.get("zone", dest_name),
            "spot": first.get("spot", dest_name),
            "morning": f"Arrive early in {dest_name}" + (f" from {origin}" if origin else "") + f" and visit {first['spot']}.",
            "afternoon": first["afternoon"],
            "evening": f"Wrap up with local shopping ({last['food']}), sunset views, and evening departure.",
            "food": first["food"],
        })
    else:
        # Day 1 = Arrival zone
        arrival_zone = dict(curated_zones[0])
        if origin and origin.lower() not in arrival_zone["morning"].lower():
            arrival_zone["morning"] = arrival_zone["morning"].rstrip(".") + f" (departing from {origin})."
        selected_modules.append(arrival_zone)

        middle_pool = list(curated_zones[1:-1])
        middle_needed = max(0, days - 2)
        ext_idx = 0

        for m_i in range(middle_needed):
            if m_i < len(middle_pool):
                selected_modules.append(dict(middle_pool[m_i]))
            else:
                theme = EXTENDED_DISCOVERY_THEMES[ext_idx % len(EXTENDED_DISCOVERY_THEMES)]
                ext_idx += 1
                selected_modules.append({
                    "title": f"{dest_name} — {theme['title']}",
                    "zone": f"Extended {dest_name} Exploration",
                    "spot": f"{dest_name} Offbeat Day {m_i + 2}",
                    "morning": theme["morning"],
                    "afternoon": theme["afternoon"],
                    "evening": theme["evening"],
                    "food": f"Local café & regional dinner in {dest_name}",
                })

        # Final Day = Departure zone
        departure_zone = dict(curated_zones[-1])
        if origin and origin.lower() not in departure_zone["evening"].lower():
            departure_zone["evening"] = departure_zone["evening"].rstrip(".") + f" back to {origin}."
        selected_modules.append(departure_zone)

    day_plans: list[dict[str, Any]] = []
    dest_id = dest_obj["id"] if dest_obj else ""
    extended_pool = list(EXTENDED_REGIONAL_ATTRACTIONS.get(dest_id, []))
    ext_regional_idx = 0

    for idx, mod in enumerate(selected_modules, start=1):
        # Keep activity+meal estimate realistic & proportionate to daily budget
        day_est = min(per_day_target, per_day_activity_food) if (budget and not costs["is_unrealistic"]) else per_day_activity_food
        evening_text = mod["evening"]
        if idx == 2 and tier_note not in evening_text:
            evening_text = f"{evening_text} ({tier_note})"

        day_spot = mod.get("spot", dest_name)
        day_title_eff = mod["title"]
        day_morning = mod["morning"]
        day_afternoon = mod["afternoon"]

        # For long multi-week trips on curated regions, enrich extended days
        # with distinct authentic regional attractions instead of generic placeholders.
        if mod.get("zone", "").startswith("Extended ") and ext_regional_idx < len(extended_pool):
            reg_name, reg_desc, _reg_dur = extended_pool[ext_regional_idx]
            ext_regional_idx += 1
            day_title_eff = f"Excursion to {reg_name}"
            day_spot = reg_name
            day_morning = f"Set off in morning hours toward {reg_name} — {reg_desc}"
            day_afternoon = f"Explore {reg_name} viewpoints and stop at a welcoming regional café or local eatery."

        summary = f"{day_title_eff} — Morning: {day_morning} Afternoon: {day_afternoon} Evening: {evening_text}"
        day_plans.append({
            "day": idx,
            "title": day_title_eff,
            "zone": mod.get("zone", dest_name),
            "attraction": day_spot,
            "morning": day_morning,
            "afternoon": day_afternoon,
            "evening": evening_text,
            "dining": mod.get("food", f"Local food in {dest_name}"),
            "summary": summary,
            "dailyBudget": per_day_target,
            "estimatedDaySpend": day_est,
        })
    return day_plans


def build_shared_itinerary_bundle(
    dest_name: str,
    days: int,
    budget: int | None,
    travelers: int,
    origin: str | None,
    dest_obj: dict[str, Any] | None,
    dates: str = "Flexible Dates",
    source: str = "Chatbot",
) -> tuple[str, dict[str, Any]]:
    """Shared destination-specific, budget-aware itinerary builder for Chatbot and Trip Planner."""
    costs = estimate_shared_itinerary_costs(
        dest_obj=dest_obj,
        dest_name=dest_name,
        days=days,
        travelers=travelers,
        user_budget=budget,
        has_origin=bool(origin),
    )

    day_plans = _select_day_modules_for_duration(
        dest_name=dest_name,
        dest_obj=dest_obj,
        days=days,
        origin=origin,
        travelers=travelers,
        budget=budget,
        costs=costs,
    )

    zone_spots = [d.get("attraction") for d in day_plans if d.get("attraction")]
    curated_attrs = list(dest_obj["attractions"]) if dest_obj else []
    combined_attrs: list[str] = []
    for a in curated_attrs + zone_spots:
        if a and a not in combined_attrs:
            combined_attrs.append(a)
    attractions = combined_attrs[:7]

    foods = (
        list(dest_obj["local_food"])
        if dest_obj
        else list(dict.fromkeys([d["dining"] for d in day_plans if d.get("dining")]))[:4]
    )
    transport_tip = (
        dest_obj["transport_tips"]
        if dest_obj
        else f"Use trains or intercity buses to reach {dest_name} affordably, and local metro/buses or shared autos for sightseeing."
    )

    route_label = f"{origin} → {dest_name}" if origin else dest_name
    budget_label = f"₹{budget:,}" if budget else f"~₹{costs['total']:,} (suggested)"
    tier_label = {"budget": "Budget-Smart", "balanced": "Balanced", "premium": "Comfort / Premium"}[costs["budget_tier"]]

    lines = [
        f"Here is your customized **{days}-Day Itinerary for {route_label}** ({travelers} traveler{'s' if travelers > 1 else ''} | Target Budget: {budget_label} | Pace: {tier_label}):",
        "",
        "**📅 Day-by-Day Plan:**",
    ]

    for dp in day_plans:
        lines.append(
            f"• **Day {dp['day']} ({dp['title']}):** {dp['morning']} {dp['afternoon']} {dp['evening']}"
        )

    lines.extend([
        "",
        f"**📍 Popular Attractions:** {', '.join(attractions[:6])}",
        f"**🍽 Food Suggestions:** {', '.join(foods[:4])}",
        f"**🚆 Transport Guide:** {transport_tip}",
        "",
        "**💰 Approximate Cost Breakdown (INR):**",
        f"• Intercity Transportation: ~₹{costs['transport']:,}",
        f"• Accommodation ({max(1, days - 1)} night{'s' if days > 2 else ''}): ~₹{costs['accommodation']:,}",
        f"• Food & Dining ({days} days): ~₹{costs['food']:,}",
        f"• Local Transport & Sightseeing: ~₹{costs['local_and_activities']:,}",
        f"• **Total Estimated Expenses: ~₹{costs['total']:,}**",
    ])

    budget_note = ""
    if budget and costs["is_unrealistic"]:
        budget_note = (
            f"Your budget of ₹{budget:,} is tight for a {days}-day trip to {dest_name} "
            f"(realistic bare-minimum is ~₹{costs['min_practical']:,}). Consider shortening to {max(2, days - 2)} days or choosing sleeper trains and hostels."
        )
        lines.append(f"⚠️ **Budget Note:** {budget_note}")
    elif budget and costs["is_tight"]:
        budget_note = (
            f"Estimated expenses (~₹{costs['total']:,}) sit slightly above ₹{budget:,}. "
            f"Opting for budget homestays and public buses keeps daily costs near your target."
        )
        lines.append(f"💡 **Budget Note:** {budget_note}")
    elif budget:
        remaining = budget - costs["total"]
        budget_note = f"Fits comfortably within ₹{budget:,} with ~₹{remaining:,} buffer for shopping or experiences."
        lines.append(f"✅ **Budget Fit:** {budget_note}")

    tips = [
        f"Group {dest_name} sightseeing by geographic zone each day to save local cab/transit time.",
        "Book sleeper/3AC trains or early buses 3–5 weeks in advance for lower fares.",
        "Eat at popular local eateries for lunch and verify attraction opening days before heading out.",
    ]
    if dest_obj:
        tips.append(f"Best time to visit {dest_name}: {dest_obj['best_time']}.")

    lines.extend([
        "",
        "**💡 Budget-Saving Tips:**",
        f"• {tips[0]}",
        f"• {tips[1]}",
        f"• {tips[2]}",
    ])
    if dest_obj:
        lines.append(f"• **Best Time to Visit:** {dest_obj['best_time']}.")
    lines.append("")
    lines.append("**Disclaimer:** All prices above are approximate planning estimates in INR, not live booking prices.")

    reply_text = "\n".join(lines)
    plan_obj = {
        "source": source,
        "title": f"{days}-Day {dest_name} Trip",
        "origin": origin or "",
        "destination": dest_name,
        "dates": dates,
        "days": days,
        "travelers": travelers,
        "budget": int(budget) if budget else int(costs["total"]),
        "estimatedTotal": int(costs["total"]),
        "dailyBudget": round((budget or costs["total"]) / max(1, days)),
        "budgetTier": tier_label,
        "budgetNote": budget_note,
        "dayPlans": day_plans,
        "itineraryItems": [{"day": dp["day"], "summary": dp["summary"], "dailyBudget": dp["dailyBudget"]} for dp in day_plans],
        "attractions": attractions[:6],
        "foodSuggestions": foods[:4],
        "costBreakdown": [
            {"label": "Intercity Transportation", "amount": costs["transport"]},
            {"label": f"Accommodation ({max(1, days - 1)} nights)", "amount": costs["accommodation"]},
            {"label": f"Food & Dining ({days} days)", "amount": costs["food"]},
            {"label": "Local Transport & Sightseeing", "amount": costs["local_and_activities"]},
        ],
        "transportationInfo": transport_tip,
        "accommodationInfo": f"Estimated stay for {max(1, days - 1)} night(s) budgeted at ~₹{costs['accommodation']:,} total (approximate, {tier_label} tier).",
        "travelTips": tips,
        "bestTime": dest_obj["best_time"] if dest_obj else "",
        "disclaimer": "All prices are approximate planning estimates in INR, not live booking prices.",
        "rawText": reply_text,
    }
    return reply_text, plan_obj


# ==============================================================================
# HELPER FUNCTIONS (HTTP / OSM / VALIDATION)
# ==============================================================================

def _http_get_json(url: str, timeout: int = 12) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": OSM_USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw)


def _http_post_json(url: str, form_data: dict[str, str], timeout: int = 18) -> Any:
    encoded = urllib.parse.urlencode(form_data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={
            "User-Agent": OSM_USER_AGENT,
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw)


def geocode_place(place: str) -> dict[str, Any]:
    """Geocode a place name using OpenStreetMap Nominatim with caching."""
    key = place.strip().lower()
    now = time.time()
    cached = _GEOCODE_CACHE.get(key)
    if cached and (now - cached[0]) < GEOCODE_TTL_SECONDS:
        return cached[1]

    url = (
        "https://nominatim.openstreetmap.org/search?format=json&limit=1&q="
        + urllib.parse.quote(place.strip())
    )
    data = _http_get_json(url, timeout=12)
    if not data:
        raise LookupError(f"Location not found: {place}")

    result = {
        "lat": float(data[0]["lat"]),
        "lon": float(data[0]["lon"]),
        "display_name": data[0].get("display_name", place.strip()),
    }
    _GEOCODE_CACHE[key] = (now, result)
    return result


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in kilometers."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


# ==============================================================================
# AI TRAVEL ASSISTANT ENGINE (RULE-BASED + READY FOR FUTURE AI MODEL)
# ==============================================================================

SORTED_DEST_KEYWORDS = sorted(DESTINATION_BY_KEYWORD.keys(), key=len, reverse=True)

NON_DESTINATION_WORDS = {
    "a", "an", "the", "trip", "a trip", "my trip", "vacation", "holiday", "tour",
    "itinerary", "travel", "somewhere", "anywhere", "place", "places", "destination",
    "destinations", "india", "domestic", "international", "abroad", "me", "us",
    "beach", "beaches", "mountain", "mountains", "hill", "hills", "nature",
    "adventure", "historical", "shopping", "relaxation", "weekend", "family",
    "couple", "solo", "friends", "people", "persons", "travelers", "travellers",
}


class TravelAssistantEngine:
    """
    Rule-based Travel Assistant Engine.
    Extracts structured travel entities (destination, origin, days, budget, travelers)
    from natural-language messages and builds customized itineraries & estimates.
    Structured so an external LLM (e.g. Gemini API) can be plugged into
    `generate_reply` without changing the Flask route or frontend contract.
    """

    ENGINE_NAME = "rule-based-v2"

    @staticmethod
    def get_ai_config() -> dict[str, Any]:
        raw_key = (
            os.environ.get("OPENAI_API_KEY")
            or os.environ.get("OPENAI_COMPATIBLE_API_KEY")
            or os.environ.get("AI_API_KEY")
            or ""
        ).strip()
        placeholder_values = {"", "your_api_key_here", "your-openai-api-key", "sk-your-key-here"}
        api_key = "" if raw_key.lower() in placeholder_values else raw_key
        base_url = (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip().rstrip("/")
        model = (os.environ.get("OPENAI_MODEL") or "gpt-4o-mini").strip() or "gpt-4o-mini"
        try:
            timeout = max(5, min(60, int(os.environ.get("OPENAI_TIMEOUT", "25"))))
        except ValueError:
            timeout = 25
        try:
            max_tokens = max(50, min(4096, int(os.environ.get("OPENAI_MAX_TOKENS", "600"))))
        except ValueError:
            max_tokens = 600
        try:
            raw_chars = int(os.environ.get("AI_MAX_OUTPUT_CHARS", "2500"))
            max_output_chars = 0 if raw_chars <= 0 else max(200, min(20000, raw_chars))
        except ValueError:
            max_output_chars = 2500
        is_local = base_url.startswith(("http://127.0.0.1", "http://localhost"))
        enabled = bool(api_key or (is_local and os.environ.get("OPENAI_BASE_URL")))
        return {
            "enabled": enabled,
            "api_key": api_key,
            "base_url": base_url,
            "model": model,
            "timeout": timeout,
            "max_tokens": max_tokens,
            "max_output_chars": max_output_chars,
        }

    @staticmethod
    def _apply_output_limit(result: dict[str, Any], max_output_chars: int) -> dict[str, Any]:
        if max_output_chars <= 0 or not isinstance(result, dict):
            return result
        reply = str(result.get("reply") or "")
        if len(reply) <= max_output_chars:
            return result
        trimmed = reply[:max_output_chars].rsplit(" ", 1)[0].rstrip() or reply[:max_output_chars]
        result["reply"] = f"{trimmed}...\n\n[Output trimmed to {max_output_chars} characters]"
        result["truncated"] = True
        return result

    def generate_reply(
        self,
        message: str,
        context: dict[str, Any] | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        ai_cfg = self.get_ai_config()
        if ai_cfg["enabled"]:
            try:
                res = self._call_openai_compatible(message, context or {}, history or [], ai_cfg)
                return self._apply_output_limit(res, ai_cfg["max_output_chars"])
            except Exception as exc:
                fallback = self._rule_based_reply(message, context or {}, history or [])
                fallback["ai_powered"] = False
                fallback["fallback_notice"] = (
                    f"OpenAI-compatible API call failed ({exc}); fell back to rule-based engine."
                )
                return self._apply_output_limit(fallback, ai_cfg["max_output_chars"])
        res = self._rule_based_reply(message, context or {}, history or [])
        res["ai_powered"] = False
        return self._apply_output_limit(res, ai_cfg["max_output_chars"])

    def _parse_ai_itinerary_plan(
        self,
        ai_text: str,
        dest_name: str,
        days: int,
        budget: int | None,
        travelers: int,
        origin: str | None,
        dest_obj: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Build a Save/PDF-compatible plan object from the AI assistant's own text response."""
        costs = estimate_shared_itinerary_costs(
            dest_obj=dest_obj,
            dest_name=dest_name,
            days=days,
            travelers=travelers,
            user_budget=budget,
            has_origin=bool(origin),
        )
        # Extract explicit Day N sections written by the AI model so PDF/Saved Trips preserve exact text
        day_matches = list(
            re.finditer(
                r"(?im)^(?:[•\-*]?\s*(?:#+\s*)?(?:\*\*)?Day\s*(\d+)\s*(?:[:\-–—]\s*([^\n*]+))?(?:\*\*)?\s*\n(.*?))(?=^(?:[•\-*]?\s*(?:#+\s*)?(?:\*\*)?Day\s*\d+\b)|\Z)",
                ai_text,
                flags=re.DOTALL,
            )
        )
        day_plans: list[dict[str, Any]] = []
        per_day = round((budget or costs["total"]) / max(1, days))

        if day_matches:
            for match in day_matches[:days]:
                d_num = int(match.group(1))
                d_title = (match.group(2) or f"Day {d_num} in {dest_name}").strip(" *:-")
                body = re.sub(r"\*+", "", (match.group(3) or "").strip())
                morn = aft = eve = ""
                for line in body.splitlines():
                    clean_l = line.strip("•-* \t")
                    low_l = clean_l.lower()
                    if low_l.startswith("morning"):
                        morn = re.sub(r"^morning\s*[:\-–]\s*", "", clean_l, flags=re.I)
                    elif low_l.startswith("afternoon"):
                        aft = re.sub(r"^afternoon\s*[:\-–]\s*", "", clean_l, flags=re.I)
                    elif low_l.startswith("evening"):
                        eve = re.sub(r"^evening\s*[:\-–]\s*", "", clean_l, flags=re.I)
                summary_txt = re.sub(r"\s+", " ", body).strip()
                day_plans.append({
                    "day": d_num,
                    "title": d_title,
                    "morning": morn or summary_txt,
                    "afternoon": aft,
                    "evening": eve,
                    "summary": summary_txt or d_title,
                    "dailyBudget": per_day,
                })
        else:
            # If user asked general questions or the AI wrote prose without "Day N:" headings,
            # fall back gracefully so only genuine itinerary responses get day cards.
            return {}

        return {
            "source": "Chatbot (AI)",
            "title": f"{days}-Day {dest_name} Trip",
            "origin": origin or "",
            "destination": dest_name,
            "dates": "Flexible Dates",
            "days": len(day_plans),
            "travelers": travelers,
            "budget": int(budget) if budget else int(costs["total"]),
            "estimatedTotal": int(costs["total"]),
            "dailyBudget": per_day,
            "dayPlans": day_plans,
            "itineraryItems": [{"day": d["day"], "summary": d["summary"], "dailyBudget": d["dailyBudget"]} for d in day_plans],
            "attractions": list(dest_obj["attractions"])[:5] if dest_obj else [],
            "foodSuggestions": list(dest_obj["local_food"])[:4] if dest_obj else [],
            "transportationInfo": dest_obj["transport_tips"] if dest_obj else "",
            "disclaimer": "Generated via configured OpenAI-compatible model; verify live timings and fares before booking.",
            "rawText": ai_text,
        }

    def _call_openai_compatible(
        self,
        message: str,
        context: dict[str, Any],
        history: list[dict[str, str]],
        ai_cfg: dict[str, Any],
    ) -> dict[str, Any]:
        system_parts = [
            "You are WanderWise AI, a helpful, accurate travel-planning assistant integrated into WanderWise.",
            "Give practical, destination-specific recommendations, food tips, transport guidance, and realistic budget advice in INR unless the user requests another currency.",
            "When building a multi-day itinerary, format each day cleanly starting with 'Day 1: <Title>', 'Day 2: <Title>', etc., with Morning, Afternoon, and Evening lines so it exports cleanly to PDF.",
            "Never invent live ticket availability or claim prices are real-time live booking quotes; note estimates as approximate.",
            f"Keep your response concise and complete within {ai_cfg['max_tokens']} tokens.",
        ]
        if context and context.get("destination"):
            ctx_summary = (
                f"Active trip context in user's workspace: destination={context.get('destination')}, "
                f"origin={context.get('origin') or 'not specified'}, days={context.get('days') or 'N/A'}, "
                f"budget=INR {context.get('budget') or 'N/A'}."
            )
            system_parts.append(ctx_summary)

        messages: list[dict[str, str]] = [{"role": "system", "content": "\n".join(system_parts)}]
        for turn in history[-6:]:
            if not isinstance(turn, dict):
                continue
            role = "assistant" if turn.get("role") == "assistant" else "user"
            txt = str(turn.get("text") or turn.get("content") or "").strip()
            if txt:
                messages.append({"role": role, "content": txt[:1500]})
        messages.append({"role": "user", "content": message})

        endpoint = f"{ai_cfg['base_url']}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if ai_cfg["api_key"]:
            headers["Authorization"] = f"Bearer {ai_cfg['api_key']}"

        body = json.dumps({
            "model": ai_cfg["model"],
            "messages": messages,
            "temperature": 0.6,
            "max_tokens": ai_cfg["max_tokens"],
        }).encode("utf-8")

        resp_data = _http_request_json(
            endpoint,
            method="POST",
            headers=headers,
            data_bytes=body,
            timeout=ai_cfg["timeout"],
        )
        choices = resp_data.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise RuntimeError("Empty choices returned by OpenAI-compatible endpoint.")
        msg_obj = choices[0].get("message") or {}
        reply_text = str(msg_obj.get("content") or "").strip()
        if not reply_text:
            raise RuntimeError("Empty assistant message returned by OpenAI-compatible endpoint.")

        parsed = self._merge_recent_slot_context(self._parse_travel_query(message), history)
        plan_obj = None
        dest_name = parsed.get("dest_name")
        days = parsed.get("days")
        if dest_name and days:
            candidate_plan = self._parse_ai_itinerary_plan(
                ai_text=reply_text,
                dest_name=dest_name,
                days=days,
                budget=parsed.get("budget"),
                travelers=parsed.get("travelers") or 1,
                origin=parsed.get("origin"),
                dest_obj=parsed.get("dest_obj"),
            )
            if candidate_plan:
                plan_obj = candidate_plan

        suggestions = (
            [f"What food to try in {dest_name}?", f"Best transport in {dest_name}", f"Packing tips for {dest_name}"]
            if dest_name
            else ["Plan a 5 day trip to Shimla under 30000", "Best hill stations in India", "Budget-saving travel tips"]
        )
        return {
            "reply": reply_text,
            "plan": plan_obj,
            "suggestions": suggestions,
            "detected_intent": "ai_chat",
            "engine": f"openai-compatible:{ai_cfg['model']}",
            "ai_powered": True,
            "model": ai_cfg["model"],
        }

    def _find_destination_in_text(self, text: str) -> dict[str, Any] | None:
        lower = text.lower()
        for keyword in SORTED_DEST_KEYWORDS:
            if re.search(r"\b" + re.escape(keyword) + r"\b", lower):
                return DESTINATION_BY_KEYWORD[keyword]
        return None

    def _extract_origin(self, text: str) -> tuple[str | None, str]:
        """Extract starting city (if specified) and return cleaned text without the origin clause."""
        patterns = [
            r"\bfrom\s+([A-Za-z][A-Za-z\s-]{1,28}?)(?=\s+(?:to|towards|for|on|under|within|with|\d|days?|nights?|people|travelers|travellers)\b|[,.!?]|$)",
            r"\b(?:starting|departing|leaving)\s+(?:from|in)\s+([A-Za-z][A-Za-z\s-]{1,28}?)(?=\s+(?:to|for|on|under|within|with|\d)\b|[,.!?]|$)",
        ]
        for pat in patterns:
            m = re.search(pat, text, flags=re.IGNORECASE)
            if m:
                candidate = m.group(1).strip(" ,.-")
                if candidate.lower() not in NON_DESTINATION_WORDS and len(candidate) >= 2:
                    cleaned = text[:m.start()] + " " + text[m.end():]
                    return candidate.title(), cleaned
        return None, text

    def _extract_unknown_destination(self, text: str) -> str | None:
        """Fallback extractor for cities/countries outside the curated DESTINATIONS list."""
        stop_lookahead = (
            r"(?=\s+(?:for|under|within|with|budget|around|about|on|by|from|during|"
            r"at|costing|rupees|rs\.?|inr|₹|\d|people|persons|travelers|travellers|days?|nights?|trip|vacation|itinerary)\b"
            r"|[,.!?]|$)"
        )
        patterns = [
            rf"\b(?:trip|travel|travelling|traveling|going|go|fly|flying|head|heading|vacation|holiday|tour|itinerary)\s+(?:to|in|at)\s+([A-Za-z][A-Za-z\s-]{{1,30}}?){stop_lookahead}",
            rf"\b(?:visit|visiting|explore|exploring)\s+([A-Za-z][A-Za-z\s-]{{1,30}}?){stop_lookahead}",
            rf"\bdays?\s+(?:in|at|to)\s+([A-Za-z][A-Za-z\s-]{{1,30}}?){stop_lookahead}",
            rf"\bplan\s+(?:my|a|an)?\s*([A-Za-z][A-Za-z\s-]{{1,26}}?)\s+(?:trip|vacation|holiday|itinerary|tour)\b",
        ]
        for pat in patterns:
            m = re.search(pat, text, flags=re.IGNORECASE)
            if m:
                candidate = re.sub(r"\s+", " ", m.group(1)).strip(" ,.-")
                words = [w for w in candidate.lower().split() if w not in {"my", "a", "an", "the"}]
                cleaned_cand = " ".join(words).strip()
                if (
                    cleaned_cand
                    and len(cleaned_cand) >= 3
                    and cleaned_cand not in NON_DESTINATION_WORDS
                    and not cleaned_cand.isdigit()
                ):
                    return cleaned_cand.title()
        return None

    def _extract_days(self, text: str) -> tuple[int | None, str | None]:
        """Extract travel duration in days and report out-of-range validation errors."""
        lower = text.lower()
        m = re.search(r"\b(-?\d+)\s*[-\s]?(?:day|days|night|nights)\b", lower)
        if m:
            days = int(m.group(1))
            if days < 1 or days > 30:
                return None, "Please choose a trip duration between 1 and 30 days."
            return days, None
        w = re.search(r"\b(\d+)\s*[-\s]?(?:week|weeks)\b", lower)
        if w:
            days = int(w.group(1)) * 7
            if days > 30:
                return None, "Please choose a trip duration between 1 and 30 days."
            return days, None
        if re.search(r"\bweekend\b", lower):
            return 2, None
        return None, None

    def _extract_travelers(self, text: str) -> int | None:
        lower = text.lower()
        m = re.search(
            r"\b(\d+)\s*(?:people|person|persons|traveler|travelers|traveller|travellers|adults?|members?|pax)\b",
            lower,
        )
        if m:
            count = int(m.group(1))
            return max(1, min(count, 50))
        fam = re.search(r"\b(?:family|group)\s+of\s+(\d+)\b", lower)
        if fam:
            return max(1, min(int(fam.group(1)), 50))
        if re.search(r"\b(?:couple|two of us)\b", lower):
            return 2
        if re.search(r"\bsolo\b", lower):
            return 1
        return None

    def _extract_budget(self, text: str) -> tuple[int | None, str | None]:
        """Extract budget in INR without confusing days or traveler counts."""
        lower = text.lower()
        # Check negative budget explicitly
        neg = re.search(r"(?:₹|rs\.?|inr|budget|under|within|have)\s*(-\d+)", lower)
        if neg:
            return None, "Budget must be a positive amount in INR."

        # Check '15k' / '1.5k' format
        k_match = re.search(r"(?:₹|rs\.?|inr|budget|under|within|of|have|around|about)?\s*(\d+(?:\.\d+)?)\s*k\b", lower)
        if k_match:
            val = int(float(k_match.group(1)) * 1000)
            if val < 500:
                return None, "Please provide a realistic budget of at least ₹500."
            return val, None

        # Explicit currency / budget cue before number
        cue_before = re.search(
            r"(?:₹|rs\.?|inr|budget(?:\s+of)?|under|within|have|around|about)\s*([\d,]{3,8})\b",
            lower,
        )
        if cue_before:
            # Make sure this number isn't followed by days/people
            after = lower[cue_before.end():].lstrip()
            if not re.match(r"^(?:day|days|night|nights|people|person|persons|traveler|travelers|traveller|travellers)\b", after):
                val = int(cue_before.group(1).replace(",", ""))
                if val < 500:
                    return None, "Please provide a realistic budget of at least ₹500."
                return val, None

        # Number followed by rupees / rs / inr
        cue_after = re.search(r"\b([\d,]{3,8})\s*(?:rupees?|rs\.?|inr)\b", lower)
        if cue_after:
            val = int(cue_after.group(1).replace(",", ""))
            if val < 500:
                return None, "Please provide a realistic budget of at least ₹500."
            return val, None

        # Standalone large number (e.g. "Kerala 5 days 10000")
        for num_m in re.finditer(r"\b([\d,]{4,8})\b", lower):
            after = lower[num_m.end():].lstrip()
            if re.match(r"^(?:day|days|night|nights|people|person|persons|traveler|travelers|traveller|travellers)\b", after):
                continue
            val = int(num_m.group(1).replace(",", ""))
            if val >= 500:
                return val, None

        return None, None

    def _parse_travel_query(self, text: str) -> dict[str, Any]:
        origin, text_without_origin = self._extract_origin(text)
        dest_obj = self._find_destination_in_text(text_without_origin)
        dest_name = dest_obj["name"] if dest_obj else self._extract_unknown_destination(text_without_origin)
        days, days_err = self._extract_days(text)
        budget, budget_err = self._extract_budget(text)
        travelers = self._extract_travelers(text)
        return {
            "origin": origin,
            "dest_obj": dest_obj,
            "dest_name": dest_name,
            "days": days,
            "days_err": days_err,
            "budget": budget,
            "budget_err": budget_err,
            "travelers": travelers,
        }

    def _merge_recent_slot_context(self, parsed: dict[str, Any], history: list[dict[str, str]]) -> dict[str, Any]:
        """If the user is answering a follow-up prompt (e.g. '4 days under 25000'), carry over prior turn's slots."""
        if not history:
            return parsed
        last_assistant = next((h.get("text", "") for h in reversed(history) if h.get("role") == "assistant"), "")
        is_followup_answer = any(
            phrase in last_assistant.lower()
            for phrase in ["please tell me", "how many days", "approximate budget", "which destination", "pick any"]
        )
        if not is_followup_answer:
            return parsed

        # Inspect last 1-2 user messages (excluding the current message if already appended)
        prior_user_msgs = [h.get("text", "") for h in history if h.get("role") == "user"][-2:]
        for prev_text in reversed(prior_user_msgs):
            prev_parsed = self._parse_travel_query(prev_text)
            if not parsed["dest_name"] and prev_parsed["dest_name"]:
                parsed["dest_name"] = prev_parsed["dest_name"]
                parsed["dest_obj"] = prev_parsed["dest_obj"]
            if not parsed["origin"] and prev_parsed["origin"]:
                parsed["origin"] = prev_parsed["origin"]
            if not parsed["days"] and prev_parsed["days"]:
                parsed["days"] = prev_parsed["days"]
            if not parsed["budget"] and prev_parsed["budget"]:
                parsed["budget"] = prev_parsed["budget"]
            if not parsed["travelers"] and prev_parsed["travelers"]:
                parsed["travelers"] = prev_parsed["travelers"]
        return parsed

    def _estimate_itinerary_costs(
        self,
        dest_obj: dict[str, Any] | None,
        dest_name: str,
        days: int,
        travelers: int,
        user_budget: int | None,
        has_origin: bool,
    ) -> dict[str, Any]:
        return estimate_shared_itinerary_costs(
            dest_obj=dest_obj,
            dest_name=dest_name,
            days=days,
            travelers=travelers,
            user_budget=user_budget,
            has_origin=has_origin,
        )

    def _build_itinerary_payload(
        self,
        dest_name: str,
        days: int,
        budget: int | None,
        travelers: int,
        origin: str | None,
        dest_obj: dict[str, Any] | None,
    ) -> tuple[str, dict[str, Any]]:
        return build_shared_itinerary_bundle(
            dest_name=dest_name,
            days=days,
            budget=budget,
            travelers=travelers,
            origin=origin,
            dest_obj=dest_obj,
            dates="Flexible Dates",
            source="Chatbot",
        )

    def _build_budget_discovery_reply(self, budget: int, days: int, travelers: int) -> dict[str, Any]:
        """Recommend destinations when user provides budget & days without a destination."""
        scored: list[tuple[int, int, dict[str, Any]]] = []
        for dest in DESTINATIONS:
            est = self._estimate_itinerary_costs(
                dest_obj=dest,
                dest_name=dest["name"],
                days=days,
                travelers=travelers,
                user_budget=budget,
                has_origin=False,
            )
            diff = abs(est["total"] - budget)
            fits = 1 if est["total"] <= budget * 1.1 else 0
            scored.append((fits, -diff, {"dest": dest, "est": est["total"]}))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        top = [item[2] for item in scored[:4]]

        lines = [
            f"With a budget of **₹{budget:,}** for **{days} days** ({travelers} traveler{'s' if travelers > 1 else ''}), "
            f"here are great destinations to consider:"
        ]
        for entry in top:
            d = entry["dest"]
            lines.append(
                f"• **{d['name']} ({d['country']})** — Est. ~₹{entry['est']:,} | Highlights: {', '.join(d['attractions'][:3])}"
            )
        lines.append("")
        lines.append("Tell me which destination you'd like (e.g., 'Plan a 4 day trip to " + top[0]["dest"]["name"] + f" under {budget}'), and I'll generate a full day-by-day itinerary!")
        lines.append("**Note:** Costs are approximate planning estimates, not live booking prices.")

        return {
            "reply": "\n".join(lines),
            "suggestions": [f"Plan a {days} day trip to {entry['dest']['name']} under {budget}" for entry in top[:3]],
            "detected_intent": "budget_destination_discovery",
            "engine": self.ENGINE_NAME,
        }

    def _rule_based_reply(
        self,
        message: str,
        context: dict[str, Any],
        history: list[dict[str, str]],
    ) -> dict[str, Any]:
        lower = message.lower().strip()

        # 1. Greeting
        if re.match(r"^(hi|hello|hey|namaste|good morning|good evening)\b", lower) and len(lower.split()) <= 5:
            return {
                "reply": (
                    "Hello! I'm the WanderWise Travel Assistant (rule-based smart engine). "
                    "Ask me to draft a custom day-by-day itinerary (e.g. 'Plan a 5 day trip to Kerala under 10000'), "
                    "recommend destinations for your budget, or suggest local food and transport tips!"
                ),
                "suggestions": [
                    "Plan a 5 day trip to Kerala under 10000",
                    "I want to visit Mumbai for 3 days with a budget of 15000",
                    "Suggest a 7-day Manali trip within 20000 rupees",
                    "I have 12000 rupees. Where can I travel for 4 days?"
                ],
                "detected_intent": "greeting",
                "engine": self.ENGINE_NAME,
            }

        parsed = self._parse_travel_query(message)
        parsed = self._merge_recent_slot_context(parsed, history)

        # Validation errors on days or budget
        if parsed["days_err"]:
            return {
                "reply": parsed["days_err"],
                "suggestions": ["Plan a 5 day trip to Kerala under 10000", "Plan a 3 day trip to Mumbai with 15000"],
                "detected_intent": "validation_error",
                "engine": self.ENGINE_NAME,
            }
        if parsed["budget_err"]:
            return {
                "reply": parsed["budget_err"],
                "suggestions": ["Plan a 5 day trip to Kerala under 10000", "Plan a 4 day trip to Jaipur under 12000"],
                "detected_intent": "validation_error",
                "engine": self.ENGINE_NAME,
            }

        dest_obj = parsed["dest_obj"]
        dest_name = parsed["dest_name"]
        days = parsed["days"]
        budget = parsed["budget"]
        travelers = parsed["travelers"] or 1
        origin = parsed["origin"]

        # 2. Food & cuisine (when user specifically asks about food without requesting a full itinerary)
        is_itinerary_request = any(
            w in lower for w in ["itinerary", "plan", "visit", "vacation", "holiday", "trip", "schedule", "suggest a"]
        ) or (days is not None and (dest_name is not None or budget is not None))

        if any(w in lower for w in ["food", "eat", "dish", "dishes", "cuisine", "restaurant", "street food"]) and not is_itinerary_request:
            if dest_obj:
                foods = ", ".join(dest_obj["local_food"])
                return {
                    "reply": f"Must-try local food in **{dest_obj['name']}**: {foods}. Look for busy local eateries or heritage markets for authentic flavors, and carry bottled water when trying street food.",
                    "suggestions": [f"Plan a {dest_obj['ideal_days'][0]} day trip to {dest_obj['name']}", f"Best transport in {dest_obj['name']}"],
                    "detected_intent": "food",
                    "engine": self.ENGINE_NAME,
                }
            if dest_name:
                return {
                    "reply": f"When visiting **{dest_name}**, seek out popular local breakfast spots, regional thalis/platters, and busy evening food streets. Use our **Nearby Places** tab to locate real restaurants and cafés on the map!",
                    "suggestions": [f"Plan a 4 day trip to {dest_name} under 15000"],
                    "detected_intent": "food_custom_city",
                    "engine": self.ENGINE_NAME,
                }
            return {
                "reply": "Ask about any specific city (like Kerala, Mumbai, Jaipur, Manali, or Tokyo) and I'll list its must-try local dishes! You can also check the Nearby Places tab for real restaurants.",
                "suggestions": ["Food to try in Kerala", "Food to try in Mumbai", "Food to try in Jaipur"],
                "detected_intent": "food_general",
                "engine": self.ENGINE_NAME,
            }

        # 3. Transport & getting around (specific question without full itinerary request)
        if any(w in lower for w in ["transport", "bus", "train", "metro", "flight", "taxi", "cab", "reach", "getting around"]) and not is_itinerary_request:
            if dest_obj:
                return {
                    "reply": f"Transport tips for **{dest_obj['name']}**: {dest_obj['transport_tips']}",
                    "suggestions": [f"Plan a {dest_obj['ideal_days'][0]} day trip to {dest_obj['name']}", f"Food in {dest_obj['name']}"],
                    "detected_intent": "transport",
                    "engine": self.ENGINE_NAME,
                }
            return {
                "reply": "For domestic trips in India, IRCTC trains and overnight buses are great value; for longer routes, compare flights early. In big cities like Mumbai, Delhi, Bengaluru, Hyderabad, and Chennai, metro networks save time and money.",
                "suggestions": ["Transport tips for Mumbai", "Transport tips for Kerala", "Transport tips for Manali"],
                "detected_intent": "transport_general",
                "engine": self.ENGINE_NAME,
            }

        # 4. Category-based destination recommendations ("Best beach destinations in India")
        category_map = {
            "beach": "beaches", "sea": "beaches", "island": "beaches",
            "mountain": "mountains", "hill": "mountains", "snow": "mountains",
            "trek": "adventure", "adventure": "adventure",
            "history": "historical", "historical": "historical", "fort": "historical", "temple": "historical",
            "nature": "nature", "waterfall": "nature", "backwater": "nature",
            "shop": "shopping", "relax": "relaxation", "honeymoon": "relaxation",
        }
        matched_cat = next((v for k, v in category_map.items() if k in lower), None)
        if matched_cat and any(w in lower for w in ["best", "recommend", "suggest", "where", "destination", "place", "places", "top"]) and not dest_name:
            is_intl = "international" in lower or "abroad" in lower or "outside india" in lower
            is_dom = "india" in lower or "domestic" in lower
            matches = [
                d for d in DESTINATIONS
                if matched_cat in d["types"]
                and (not is_intl or d["scope"] == "international")
                and (not is_dom or d["scope"] == "domestic")
            ][:4]
            if not matches:
                matches = [d for d in DESTINATIONS if matched_cat in d["types"]][:4]
            bullet_list = "\n".join(
                f"• **{d['name']} ({d['country']})** — ~₹{d['daily_cost_inr']:,}/day. {d['description']}"
                for d in matches
            )
            return {
                "reply": f"Top {matched_cat} destinations I recommend:\n{bullet_list}\n\n**Note:** Estimated daily budgets are approximate. Ask me to plan a trip to any of these!",
                "suggestions": [f"Plan a 4 day trip to {matches[0]['name']} under 15000", f"Food in {matches[0]['name']}"],
                "detected_intent": "destination_recommendation",
                "engine": self.ENGINE_NAME,
            }

        # 5. Open budget/duration discovery ("I have 12000 rupees. Where can I travel for 4 days?")
        if not dest_name and (budget is not None or days is not None) and any(
            w in lower for w in ["where", "which place", "suggest", "recommend", "can i travel", "can i go", "options"]
        ):
            eff_days = days or 4
            eff_budget = budget or 15000
            return self._build_budget_discovery_reply(eff_budget, eff_days, travelers)

        # 6. Itinerary / Trip Planning — ask ONLY for missing critical info!
        if dest_name and days is not None:
            # We have destination + days (and optional budget/origin/travelers)
            if budget is None and any(w in lower for w in ["plan", "itinerary", "trip", "vacation", "visit", "suggest"]):
                typical = (dest_obj["daily_cost_inr"] * days) if dest_obj else (2600 * days)
                return {
                    "reply": (
                        f"Great choice — a **{days}-day trip to {dest_name}**! "
                        f"What is your approximate **budget (in INR)**? "
                        f"(A typical mid-range {days}-day trip to {dest_name} is around ₹{typical:,}, or reply e.g. 'under 15000' to tailor the plan.)"
                    ),
                    "suggestions": [
                        f"Under {typical}",
                        f"Under {max(5000, round(typical * 0.7, -3))}",
                        f"Plan a {days} day trip to {dest_name} under {typical}"
                    ],
                    "detected_intent": "missing_budget",
                    "engine": self.ENGINE_NAME,
                }

            reply_text, plan_obj = self._build_itinerary_payload(
                dest_name=dest_name,
                days=days,
                budget=budget,
                travelers=travelers,
                origin=origin,
                dest_obj=dest_obj,
            )
            return {
                "reply": reply_text,
                "plan": plan_obj,
                "suggestions": [
                    f"What food to try in {dest_name}?",
                    f"Best transport in {dest_name}",
                    f"Packing tips for {dest_name}"
                ],
                "detected_intent": "itinerary",
                "engine": self.ENGINE_NAME,
            }

        # Destination given without days (e.g., "Plan my Goa vacation for 2 people")
        if dest_name and days is None and is_itinerary_request:
            ideal_range = f"{dest_obj['ideal_days'][0]}–{dest_obj['ideal_days'][1]} days" if dest_obj else "3–5 days"
            missing_parts = ["how many **days** you plan to travel"]
            if budget is None:
                missing_parts.append("your approximate **budget (in INR)**")
            missing_str = " and ".join(missing_parts)
            traveler_note = f" for **{travelers} travelers**" if parsed["travelers"] else ""
            budget_note = f" within **₹{budget:,}**" if budget else ""
            return {
                "reply": (
                    f"I'd be happy to plan your **{dest_name}** trip{traveler_note}{budget_note}! "
                    f"Please tell me {missing_str} (most travelers spend {ideal_range} in {dest_name})."
                ),
                "suggestions": [
                    f"{dest_obj['ideal_days'][0] if dest_obj else 4} days under {budget or 20000}",
                    f"5 days under {budget or 25000}",
                ],
                "detected_intent": "missing_duration_or_budget",
                "engine": self.ENGINE_NAME,
            }

        # Itinerary phrase with NO destination at all
        if is_itinerary_request and not dest_name:
            if budget is not None or days is not None:
                return self._build_budget_discovery_reply(budget or 15000, days or 4, travelers)
            return {
                "reply": (
                    "Which **destination** would you like to visit? "
                    "You can also mention your days and budget — for example: 'Plan a 5 day trip to Kerala under 10000' or 'Visit Mumbai for 3 days with 15000'."
                ),
                "suggestions": [
                    "Plan a 5 day trip to Kerala under 10000",
                    "I want to visit Mumbai for 3 days with a budget of 15000",
                    "Suggest a 7-day Manali trip within 20000 rupees",
                ],
                "detected_intent": "missing_destination",
                "engine": self.ENGINE_NAME,
            }

        # 7. Packing & Weather
        if any(w in lower for w in ["pack", "packing", "luggage", "bag", "weather", "climate", "best time", "season"]):
            extra = f" Best time for **{dest_obj['name']}** is {dest_obj['best_time']}." if dest_obj else ""
            return {
                "reply": (
                    f"Smart packing rule: pack versatile layers, comfortable walking shoes, a power bank, "
                    f"copies of your ID/bookings, and basic first-aid.{extra} "
                    f"Open the **Packing List** tab to auto-generate an interactive checklist tailored to your weather and trip length!"
                ),
                "suggestions": ["Plan a 7 day trip to Manali under 20000", "Plan a 4 day trip to Kashmir under 22000"],
                "detected_intent": "packing_weather",
                "engine": self.ENGINE_NAME,
            }

        # 8. General budget tips
        if any(w in lower for w in ["budget", "cost", "cheap", "expensive", "money", "save", "afford"]):
            cost_note = (
                f"For **{dest_obj['name']}**, a typical mid-range estimate is around ₹{dest_obj['daily_cost_inr']:,} per person/day (excluding long-haul flights)."
                if dest_obj
                else ""
            )
            return {
                "reply": (
                    f"{cost_note}\nBudget-saving tips:\n"
                    "• Travel in shoulder season for 20–35% lower hotel rates.\n"
                    "• Book trains or flights 3–6 weeks ahead.\n"
                    "• Mix local cafés/street food with sit-down dining.\n"
                    "• Use our **Budget Optimizer** tab for a full category-by-category estimate!"
                ).strip(),
                "suggestions": ["I have 12000 rupees. Where can I travel for 4 days?", "Plan a 5 day trip to Kerala under 10000"],
                "detected_intent": "budget",
                "engine": self.ENGINE_NAME,
            }

        # 9. Specific destination overview (when user simply types e.g. "Kerala" or "Tell me about Kashmir")
        if dest_obj:
            spots = ", ".join(dest_obj["attractions"][:4])
            foods = ", ".join(dest_obj["local_food"][:3])
            return {
                "reply": (
                    f"**{dest_obj['name']}, {dest_obj['country']}** — {dest_obj['description']}\n"
                    f"• Top sights: {spots}\n"
                    f"• Must-try food: {foods}\n"
                    f"• Ideal duration: {dest_obj['ideal_days'][0]}–{dest_obj['ideal_days'][1]} days | Best time: {dest_obj['best_time']}\n"
                    f"• Typical budget: ~₹{dest_obj['daily_cost_inr']:,}/day (approximate estimate)"
                ),
                "suggestions": [
                    f"Plan a {dest_obj['ideal_days'][0]} day trip to {dest_obj['name']} under {dest_obj['ideal_days'][0] * dest_obj['daily_cost_inr']}",
                    f"Transport tips for {dest_obj['name']}",
                    f"Food in {dest_obj['name']}"
                ],
                "detected_intent": "destination_info",
                "engine": self.ENGINE_NAME,
            }

        # 10. General help fallback
        return {
            "reply": (
                "I'm ready to help you plan smarter! Try asking me:\n"
                "• 'Plan a 5 day trip to Kerala under 10000'\n"
                "• 'I want to visit Mumbai for 3 days with a budget of 15000'\n"
                "• 'Suggest a 7-day Manali trip within 20000 rupees'\n"
                "• 'I have 12000 rupees. Where can I travel for 4 days?'"
            ),
            "suggestions": [
                "Plan a 5 day trip to Kerala under 10000",
                "I want to visit Mumbai for 3 days with a budget of 15000",
                "Suggest a 7-day Manali trip within 20000 rupees",
                "I have 12000 rupees. Where can I travel for 4 days?"
            ],
            "detected_intent": "general_help",
            "engine": self.ENGINE_NAME,
        }


assistant_engine = TravelAssistantEngine()


# ==============================================================================
# ROUTES — PAGES & STATIC ASSETS
# ==============================================================================

@app.route("/")
def serve_index():
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/style.css")
def serve_css():
    return send_from_directory(BASE_DIR, "style.css")


@app.route("/script.js")
def serve_js():
    return send_from_directory(BASE_DIR, "script.js")


@app.route("/animations/<path:filename>")
def serve_animation(filename: str):
    return send_from_directory(os.path.join(BASE_DIR, "animations"), filename)


@app.route("/assets/<path:filename>")
def serve_assets(filename: str):
    return send_from_directory(os.path.join(BASE_DIR, "assets"), filename)


@app.route("/api/health")
def api_health():
    ai_cfg = TravelAssistantEngine.get_ai_config()
    return jsonify({
        "status": "ok",
        "app": "WanderWise",
        "assistant_engine": f"openai-compatible:{ai_cfg['model']}" if ai_cfg["enabled"] else assistant_engine.ENGINE_NAME,
        "ai_configured": bool(ai_cfg["enabled"]),
        "ai_model": ai_cfg["model"] if ai_cfg["enabled"] else None,
        "ai_base_url": ai_cfg["base_url"],
        "ai_max_tokens": ai_cfg["max_tokens"],
        "ai_max_output_chars": ai_cfg["max_output_chars"],
    })


# ==============================================================================
# ROUTES — GEOCODING
# ==============================================================================

@app.route("/api/geocode")
def api_geocode():
    query = (request.args.get("q") or "").strip()
    if not query:
        return jsonify({"error": "Missing location query parameter 'q'."}), 400
    try:
        data = geocode_place(query)
        return jsonify(data)
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception as exc:
        return jsonify({"error": f"Geocoding service temporarily unavailable: {exc}"}), 503


# ==============================================================================
# ROUTES — AI TRAVEL ASSISTANT
# ==============================================================================

def _resolve_itinerary_destination(dest_raw: str) -> tuple[str | None, dict[str, Any] | None, str | None]:
    """Validate and resolve a destination to curated data or a verified place name."""
    cleaned = re.sub(r"\s+", " ", str(dest_raw or "")).strip(" ,.-")
    if len(cleaned) < 2 or len(cleaned) > 80:
        return None, None, "Please enter a valid destination city (at least 2 characters)."
    if re.search(r"[^A-Za-z\s,.'-]", cleaned) or cleaned.lower() in _ITINERARY_BAD_INPUTS:
        return None, None, (
            f"'{cleaned}' does not appear to be a valid destination name. "
            "Please try a real city or select from Shimla, Goa, Kerala, Manali, Jaipur, Mumbai, or Delhi."
        )

    lower = cleaned.lower()
    if lower in DESTINATION_BY_KEYWORD:
        dest_obj = DESTINATION_BY_KEYWORD[lower]
        return dest_obj["name"], dest_obj, None

    for kw in SORTED_DEST_KEYWORDS:
        if re.search(r"\b" + re.escape(kw) + r"\b", lower):
            dest_obj = DESTINATION_BY_KEYWORD[kw]
            return dest_obj["name"], dest_obj, None

    if lower in CITY_COORDINATES or lower in CITY_TRANSPORT_CODES:
        return cleaned.title(), None, None

    # Verify via Nominatim when reachable; reject only if Nominatim explicitly finds no match
    try:
        geo = geocode_place(cleaned)
        display_city = (geo.get("display_name") or cleaned).split(",")[0].strip() or cleaned.title()
        return display_city, None, None
    except ValueError:
        return None, None, (
            f"Unsupported or unrecognized destination '{cleaned}'. "
            "Please enter a valid city or choose destinations like Shimla, Goa, Kerala, Manali, or Jaipur."
        )
    except Exception:
        # Offline fallback: allow plausible multi-letter place names, reject obvious gibberish
        if not re.search(r"[aeiou]", lower) or re.search(r"[bcdfghjklmnpqrstvwxz]{5,}", lower):
            return None, None, f"Unsupported destination '{cleaned}'. Please enter a valid city name."
        return cleaned.title(), None, None


@app.route("/api/itinerary/generate", methods=["POST"])
def api_generate_itinerary():
    try:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "Invalid JSON request body."}), 400

        origin = re.sub(r"\s+", " ", str(payload.get("origin") or "")).strip()
        destination_raw = re.sub(r"\s+", " ", str(payload.get("destination") or "")).strip()
        dates = str(payload.get("dates") or "Flexible Dates").strip() or "Flexible Dates"

        if len(origin) < 2 or len(origin) > 80:
            return jsonify({"error": "Please enter a valid starting city."}), 400
        if not destination_raw:
            return jsonify({"error": "Please enter a destination city."}), 400
        if origin.lower() == destination_raw.lower():
            return jsonify({"error": "Starting city and destination cannot be the same."}), 400

        try:
            days = int(payload.get("days") or 0)
            budget = int(float(payload.get("budget") or 0))
            travelers = int(payload.get("travelers") or 1)
        except (TypeError, ValueError):
            return jsonify({"error": "Days, budget, and travellers must be valid numbers."}), 400

        if days < 1 or days > 30:
            return jsonify({"error": "Trip duration must be between 1 and 30 days."}), 400
        if budget <= 0:
            return jsonify({"error": "Travel budget must be greater than zero."}), 400
        if travelers < 1 or travelers > 20:
            return jsonify({"error": "Number of travellers must be between 1 and 20."}), 400

        dest_name, dest_obj, err_msg = _resolve_itinerary_destination(destination_raw)
        if err_msg or not dest_name:
            return jsonify({"error": err_msg or "Unsupported destination."}), 400

        _, plan_obj = build_shared_itinerary_bundle(
            dest_name=dest_name,
            days=days,
            budget=budget,
            travelers=travelers,
            origin=origin,
            dest_obj=dest_obj,
            dates=dates,
            source="Trip Planner",
        )
        return jsonify({"status": "ok", "plan": plan_obj}), 200
    except Exception as exc:
        return jsonify({"error": f"Unable to generate itinerary: {exc}"}), 500


@app.route("/api/chat", methods=["POST"])
@app.route("/api/assistant", methods=["POST"])
def api_chat():
    try:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "Invalid JSON request body. Expected a JSON object."}), 400

        message = str(payload.get("message") or "").strip()
        if not message:
            return jsonify({"error": "Please enter a message before sending."}), 400
        if len(message) > 1000:
            return jsonify({"error": "Message is too long (max 1000 characters)."}), 400

        context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
        history = payload.get("history") if isinstance(payload.get("history"), list) else []

        result = assistant_engine.generate_reply(message=message, context=context, history=history)
        return jsonify(result), 200
    except Exception as exc:
        return jsonify({"error": f"Assistant server error: {exc}"}), 500


@app.errorhandler(405)
def handle_method_not_allowed(exc):
    if request.path.startswith("/api/"):
        return jsonify({"error": f"Method {request.method} is not allowed on {request.path}."}), 405
    return exc


@app.errorhandler(500)
def handle_internal_error(exc):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Internal Flask server error. Please try again."}), 500
    return exc


# ==============================================================================
# ROUTES — SMART DESTINATION FINDER
# ==============================================================================

@app.route("/api/destinations/recommend", methods=["POST"])
def api_recommend_destinations():
    payload = request.get_json(silent=True) or {}

    travel_type = str(payload.get("travel_type") or "all").strip().lower()
    weather = str(payload.get("weather") or "any").strip().lower()
    scope = str(payload.get("scope") or "all").strip().lower()

    try:
        budget = float(payload.get("budget") or 0)
        days = int(payload.get("days") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "Budget and days must be valid numbers."}), 400

    if budget <= 0 or days < 1 or days > 30:
        return jsonify({"error": "Please provide a positive budget and between 1 and 30 travel days."}), 400

    scored: list[tuple[int, bool, dict[str, Any]]] = []

    for dest in DESTINATIONS:
        if scope in ("domestic", "international") and dest["scope"] != scope:
            continue

        score = 0
        reasons: list[str] = []

        if travel_type == "all" or travel_type in dest["types"]:
            score += 40
            if travel_type != "all":
                reasons.append(f"Matches {travel_type.title()} style")

        if weather == "any" or weather in dest["weather_tags"]:
            score += 20
            if weather != "any":
                reasons.append(f"{weather.title()} weather fit")

        est_trip_cost = dest["daily_cost_inr"] * days
        # International flights add baseline travel overhead
        if dest["scope"] == "international":
            est_trip_cost += 28000
        else:
            est_trip_cost += 4500

        if est_trip_cost <= budget * 1.05:
            score += 30
            reasons.append("Fits your budget")
        elif est_trip_cost <= budget * 1.35:
            score += 10
            reasons.append("Slightly above budget (adjustable)")

        min_d, max_d = dest["ideal_days"]
        if min_d <= days <= max_d:
            score += 15
            reasons.append(f"Great for {days} days")

        exact_match = (
            (travel_type == "all" or travel_type in dest["types"])
            and (weather == "any" or weather in dest["weather_tags"])
            and est_trip_cost <= budget * 1.15
        )

        enriched = {
            "id": dest["id"],
            "name": dest["name"],
            "country": dest["country"],
            "scope": dest["scope"],
            "types": dest["types"],
            "image": dest["image"],
            "description": dest["description"],
            "estimated_budget": int(round(est_trip_cost, -2)),
            "recommended_duration": f"{min_d}–{max_d} days",
            "attractions": dest["attractions"],
            "best_time": dest["best_time"],
            "match_reasons": reasons or ["Popular traveler favorite"],
            "exact_match": exact_match,
        }
        scored.append((score, exact_match, enriched))

    scored.sort(key=lambda item: (item[0], 1 if item[1] else 0), reverse=True)
    recommendations = [item[2] for item in scored[:6]]

    return jsonify({
        "recommendations": recommendations,
        "count": len(recommendations),
        "note": "Estimated budgets include approximate stay, food, local travel, and baseline transit in INR.",
    })


# ==============================================================================
# ROUTES — BUDGET OPTIMIZER (DESTINATION-SPECIFIC & DISTANCE-AWARE)
# ==============================================================================

CITY_COORDINATES: dict[str, tuple[float, float]] = {
    "bidar": (17.9104, 77.5199),
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "goa": (15.4909, 73.8278),
    "kerala": (9.9312, 76.2673),
    "kochi": (9.9312, 76.2673),
    "alleppey": (9.4981, 76.3388),
    "munnar": (10.0889, 77.0595),
    "mumbai": (19.0760, 72.8777),
    "bombay": (19.0760, 72.8777),
    "manali": (32.2432, 77.1892),
    "shimla": (31.1048, 77.1734),
    "jaipur": (26.9124, 75.7873),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "ooty": (11.4102, 76.6950),
    "darjeeling": (27.0410, 88.2663),
    "kashmir": (34.0837, 74.7973),
    "srinagar": (34.0837, 74.7973),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
    "kolkata": (22.5726, 88.3639),
    "ahmedabad": (23.0225, 72.5714),
    "udaipur": (24.5854, 73.7125),
    "rishikesh": (30.0869, 78.2676),
    "varanasi": (25.3176, 82.9739),
    "leh": (34.1526, 77.5771),
    "leh-ladakh": (34.1526, 77.5771),
    "ladakh": (34.1526, 77.5771),
    "andaman": (11.6234, 92.7265),
    "andaman islands": (11.6234, 92.7265),
    "mysuru": (12.2958, 76.6394),
    "mysore": (12.2958, 76.6394),
    "coorg": (12.3375, 75.8069),
    "chandigarh": (30.7333, 76.7794),
    "dubai": (25.2048, 55.2708),
    "bali": (-8.3405, 115.0920),
    "singapore": (1.3521, 103.8198),
    "thailand": (13.7563, 100.5018),
    "bangkok": (13.7563, 100.5018),
    "phuket": (7.8804, 98.3923),
    "paris": (48.8566, 2.3522),
    "tokyo": (35.6762, 139.6503),
    "swiss alps": (46.6863, 7.8632),
    "interlaken": (46.6863, 7.8632),
    "switzerland": (46.6863, 7.8632),
    "maldives": (4.1755, 73.5093),
    "london": (51.5072, -0.1276),
}

# Destination-specific approximate INR cost profiles:
#   room: per room per night
#   food: per person per day
#   local: local transport per person per day
#   activity: sightseeing & activities per person (for the trip)
#   misc_pct: miscellaneous buffer ratio
DESTINATION_PRICING: dict[str, dict[str, Any]] = {
    "goa": {
        "label": "Goa",
        "misc_pct": 0.08,
        "budget":   {"room": 1400, "food": 550,  "local": 450,  "activity": 1400},
        "standard": {"room": 4000, "food": 1300, "local": 950,  "activity": 3500},
        "luxury":   {"room": 12000,"food": 3200, "local": 2500, "activity": 8500},
    },
    "kerala": {
        "label": "Kerala",
        "misc_pct": 0.08,
        "budget":   {"room": 1250, "food": 480,  "local": 380,  "activity": 1600},
        "standard": {"room": 3400, "food": 1100, "local": 850,  "activity": 4200},
        "luxury":   {"room": 9800, "food": 2600, "local": 2200, "activity": 9500},
    },
    "mumbai": {
        "label": "Mumbai",
        "misc_pct": 0.09,
        "budget":   {"room": 1800, "food": 520,  "local": 250,  "activity": 1000},
        "standard": {"room": 4800, "food": 1400, "local": 750,  "activity": 2800},
        "luxury":   {"room": 14500,"food": 3800, "local": 2600, "activity": 7000},
    },
    "manali": {
        "label": "Manali",
        "misc_pct": 0.09,
        "budget":   {"room": 1100, "food": 460,  "local": 420,  "activity": 1800},
        "standard": {"room": 3000, "food": 1050, "local": 1150, "activity": 4600},
        "luxury":   {"room": 8800, "food": 2500, "local": 2900, "activity": 10500},
    },
    "shimla": {
        "label": "Shimla",
        "misc_pct": 0.08,
        "budget":   {"room": 1150, "food": 450,  "local": 350,  "activity": 1200},
        "standard": {"room": 3200, "food": 1000, "local": 900,  "activity": 3000},
        "luxury":   {"room": 9200, "food": 2400, "local": 2300, "activity": 7200},
    },
    "jaipur": {
        "label": "Jaipur",
        "misc_pct": 0.08,
        "budget":   {"room": 1050, "food": 420,  "local": 320,  "activity": 1100},
        "standard": {"room": 3100, "food": 1050, "local": 800,  "activity": 2900},
        "luxury":   {"room": 10500,"food": 2800, "local": 2200, "activity": 7500},
    },
    "delhi": {
        "label": "Delhi",
        "misc_pct": 0.08,
        "budget":   {"room": 1450, "food": 480,  "local": 220,  "activity": 900},
        "standard": {"room": 3900, "food": 1250, "local": 650,  "activity": 2400},
        "luxury":   {"room": 12500,"food": 3500, "local": 2400, "activity": 6500},
    },
    "bengaluru": {
        "label": "Bengaluru",
        "misc_pct": 0.08,
        "budget":   {"room": 1500, "food": 500,  "local": 300,  "activity": 850},
        "standard": {"room": 4100, "food": 1300, "local": 850,  "activity": 2300},
        "luxury":   {"room": 12000,"food": 3400, "local": 2400, "activity": 6000},
    },
    "ooty": {
        "label": "Ooty",
        "misc_pct": 0.07,
        "budget":   {"room": 1100, "food": 430,  "local": 360,  "activity": 1050},
        "standard": {"room": 2900, "food": 950,  "local": 880,  "activity": 2600},
        "luxury":   {"room": 8200, "food": 2200, "local": 2100, "activity": 6200},
    },
    "darjeeling": {
        "label": "Darjeeling",
        "misc_pct": 0.07,
        "budget":   {"room": 1000, "food": 400,  "local": 340,  "activity": 1150},
        "standard": {"room": 2750, "food": 900,  "local": 850,  "activity": 2800},
        "luxury":   {"room": 7800, "food": 2100, "local": 2000, "activity": 6500},
    },
    "kashmir": {
        "label": "Kashmir",
        "misc_pct": 0.10,
        "budget":   {"room": 1450, "food": 520,  "local": 500,  "activity": 2000},
        "standard": {"room": 3800, "food": 1200, "local": 1300, "activity": 5000},
        "luxury":   {"room": 11500,"food": 2900, "local": 3200, "activity": 11500},
    },
    "hyderabad": {
        "label": "Hyderabad",
        "misc_pct": 0.08,
        "budget":   {"room": 1250, "food": 450,  "local": 280,  "activity": 950},
        "standard": {"room": 3400, "food": 1100, "local": 750,  "activity": 2500},
        "luxury":   {"room": 10200,"food": 2900, "local": 2100, "activity": 6400},
    },
    "chennai": {
        "label": "Chennai",
        "misc_pct": 0.08,
        "budget":   {"room": 1200, "food": 420,  "local": 260,  "activity": 800},
        "standard": {"room": 3300, "food": 1000, "local": 720,  "activity": 2200},
        "luxury":   {"room": 9800, "food": 2700, "local": 2000, "activity": 5800},
    },
    "munnar": {
        "label": "Munnar",
        "misc_pct": 0.08,
        "budget":   {"room": 1200, "food": 460,  "local": 400,  "activity": 1300},
        "standard": {"room": 3300, "food": 1050, "local": 950,  "activity": 3200},
        "luxury":   {"room": 9500, "food": 2500, "local": 2400, "activity": 7800},
    },
    "rishikesh": {
        "label": "Rishikesh",
        "misc_pct": 0.07,
        "budget":   {"room": 900,  "food": 380,  "local": 260,  "activity": 1500},
        "standard": {"room": 2500, "food": 880,  "local": 680,  "activity": 3400},
        "luxury":   {"room": 7500, "food": 2100, "local": 1900, "activity": 7800},
    },
    "udaipur": {
        "label": "Udaipur",
        "misc_pct": 0.08,
        "budget":   {"room": 1300, "food": 460,  "local": 320,  "activity": 1250},
        "standard": {"room": 3700, "food": 1150, "local": 850,  "activity": 3300},
        "luxury":   {"room": 13500,"food": 3200, "local": 2400, "activity": 8500},
    },
    "leh-ladakh": {
        "label": "Leh-Ladakh",
        "misc_pct": 0.10,
        "budget":   {"room": 1500, "food": 550,  "local": 650,  "activity": 2200},
        "standard": {"room": 4000, "food": 1250, "local": 1600, "activity": 5500},
        "luxury":   {"room": 11000,"food": 2800, "local": 3600, "activity": 12000},
    },
    "andaman": {
        "label": "Andaman Islands",
        "misc_pct": 0.09,
        "budget":   {"room": 1700, "food": 600,  "local": 520,  "activity": 2500},
        "standard": {"room": 4600, "food": 1400, "local": 1200, "activity": 6000},
        "luxury":   {"room": 13500,"food": 3400, "local": 2800, "activity": 13500},
    },
    "varanasi": {
        "label": "Varanasi",
        "misc_pct": 0.07,
        "budget":   {"room": 950,  "food": 360,  "local": 240,  "activity": 900},
        "standard": {"room": 2600, "food": 850,  "local": 620,  "activity": 2200},
        "luxury":   {"room": 8000, "food": 2200, "local": 1800, "activity": 5800},
    },
    "bali": {
        "label": "Bali",
        "misc_pct": 0.09,
        "budget":   {"room": 2400, "food": 1100, "local": 750,  "activity": 3500},
        "standard": {"room": 6500, "food": 2200, "local": 1500, "activity": 7500},
        "luxury":   {"room": 19000,"food": 5000, "local": 3600, "activity": 16000},
    },
    "dubai": {
        "label": "Dubai",
        "misc_pct": 0.10,
        "budget":   {"room": 4800, "food": 1700, "local": 950,  "activity": 5500},
        "standard": {"room": 10500,"food": 3200, "local": 2100, "activity": 12000},
        "luxury":   {"room": 28000,"food": 7200, "local": 5200, "activity": 26000},
    },
    "singapore": {
        "label": "Singapore",
        "misc_pct": 0.09,
        "budget":   {"room": 5200, "food": 1600, "local": 850,  "activity": 6000},
        "standard": {"room": 11500,"food": 3100, "local": 1800, "activity": 12500},
        "luxury":   {"room": 29000,"food": 7000, "local": 4500, "activity": 25000},
    },
    "thailand": {
        "label": "Bangkok & Phuket",
        "misc_pct": 0.08,
        "budget":   {"room": 2100, "food": 950,  "local": 650,  "activity": 3200},
        "standard": {"room": 5500, "food": 2000, "local": 1400, "activity": 7000},
        "luxury":   {"room": 16500,"food": 4600, "local": 3400, "activity": 15000},
    },
    "paris": {
        "label": "Paris",
        "misc_pct": 0.10,
        "budget":   {"room": 6800, "food": 2400, "local": 1100, "activity": 6500},
        "standard": {"room": 14500,"food": 4500, "local": 2200, "activity": 13500},
        "luxury":   {"room": 36000,"food": 9500, "local": 5500, "activity": 28000},
    },
    "tokyo": {
        "label": "Tokyo",
        "misc_pct": 0.09,
        "budget":   {"room": 5400, "food": 1900, "local": 1000, "activity": 5500},
        "standard": {"room": 12000,"food": 3800, "local": 2000, "activity": 11500},
        "luxury":   {"room": 32000,"food": 8500, "local": 5000, "activity": 24000},
    },
    "swiss-alps": {
        "label": "Interlaken & Swiss Alps",
        "misc_pct": 0.10,
        "budget":   {"room": 8200, "food": 2800, "local": 1800, "activity": 8500},
        "standard": {"room": 17500,"food": 5200, "local": 3400, "activity": 16500},
        "luxury":   {"room": 42000,"food": 11000,"local": 7200, "activity": 32000},
    },
    "maldives": {
        "label": "Maldives",
        "misc_pct": 0.10,
        "budget":   {"room": 5500, "food": 2000, "local": 1200, "activity": 6000},
        "standard": {"room": 16000,"food": 4500, "local": 2800, "activity": 14000},
        "luxury":   {"room": 48000,"food": 10500,"local": 6500, "activity": 30000},
    },
}

PRICING_ALIASES = {
    "bombay": "mumbai",
    "new delhi": "delhi",
    "bangalore": "bengaluru",
    "srinagar": "kashmir",
    "gulmarg": "kashmir",
    "pahalgam": "kashmir",
    "kochi": "kerala",
    "alleppey": "kerala",
    "alappuzha": "kerala",
    "kovalam": "kerala",
    "wayanad": "kerala",
    "coonoor": "ooty",
    "leh": "leh-ladakh",
    "ladakh": "leh-ladakh",
    "bangkok": "thailand",
    "phuket": "thailand",
    "switzerland": "swiss-alps",
    "interlaken": "swiss-alps",
    "andaman islands": "andaman",
}


def _resolve_city_coords(place: str) -> tuple[float, float, str] | None:
    key = place.strip().lower()
    if key in CITY_COORDINATES:
        lat, lon = CITY_COORDINATES[key]
        return lat, lon, "Known city coordinates"
    for known, coords in CITY_COORDINATES.items():
        if re.search(r"\b" + re.escape(known) + r"\b", key):
            return coords[0], coords[1], "Known city coordinates"
    try:
        geo = geocode_place(place)
        return float(geo["lat"]), float(geo["lon"]), "OpenStreetMap Nominatim"
    except Exception:
        return None


def _estimate_route_transport(
    origin: str,
    destination: str,
    preference: str,
    is_international: bool,
) -> dict[str, Any]:
    """Calculate approximate round-trip transport cost per person based on route distance and travel style."""
    if origin.strip().lower() == destination.strip().lower():
        same_city_rates = {"budget": 300, "standard": 750, "luxury": 1800}
        return {
            "per_person": same_city_rates[preference],
            "distance_km": 20,
            "mode_label": "Local city commute",
            "distance_source": "Same-city estimate",
        }

    orig_coords = _resolve_city_coords(origin)
    dest_coords = _resolve_city_coords(destination)

    if orig_coords and dest_coords:
        straight_km = haversine_km(orig_coords[0], orig_coords[1], dest_coords[0], dest_coords[1])
        # Apply ~1.22 route curvature multiplier for realistic surface/travel distance
        one_way_km = max(30, round(straight_km * 1.22))
        distance_source = (
            "City coordinate distance"
            if orig_coords[2] == dest_coords[2] == "Known city coordinates"
            else "Geocoded route distance"
        )
    else:
        one_way_km = 3800 if is_international else 650
        distance_source = "Approximate default distance (city coordinates unavailable)"

    if is_international:
        if preference == "budget":
            per_person = round(max(16000, 9000 + one_way_km * 3.8), -2)
            mode_label = "Budget economy return flight"
        elif preference == "standard":
            per_person = round(max(26000, 14000 + one_way_km * 5.8), -2)
            mode_label = "Standard economy return flight"
        else:
            per_person = round(max(55000, 28000 + one_way_km * 11.5), -2)
            mode_label = "Premium / business return flight & transfers"
    else:
        if preference == "budget":
            per_person = round(max(650, 350 + one_way_km * 2.4), -1)
            mode_label = "Sleeper train / budget bus (round trip)"
        elif preference == "standard":
            if one_way_km <= 900:
                per_person = round(max(1500, 700 + one_way_km * 4.4), -1)
                mode_label = "3AC train / AC Volvo bus (round trip)"
            else:
                per_person = round(4200 + one_way_km * 4.2, -1)
                mode_label = "Economy flight / 2AC train (round trip)"
        else:
            if one_way_km <= 350:
                per_person = round(2500 + one_way_km * 18.0, -1)
                mode_label = "Private chauffeur-driven SUV (round trip)"
            else:
                per_person = round(9500 + one_way_km * 5.2, -1)
                mode_label = "Full-service return flight & airport cab"

    return {
        "per_person": int(per_person),
        "distance_km": one_way_km,
        "mode_label": mode_label,
        "distance_source": distance_source,
    }


def _resolve_destination_pricing(destination: str, is_international: bool) -> tuple[dict[str, Any], bool]:
    lower = destination.strip().lower()
    if lower in DESTINATION_PRICING:
        return DESTINATION_PRICING[lower], True
    if lower in PRICING_ALIASES:
        return DESTINATION_PRICING[PRICING_ALIASES[lower]], True
    for alias, key in PRICING_ALIASES.items():
        if re.search(r"\b" + re.escape(alias) + r"\b", lower):
            return DESTINATION_PRICING[key], True
    for key, profile in DESTINATION_PRICING.items():
        if re.search(r"\b" + re.escape(key) + r"\b", lower):
            return profile, True

    # Graceful fallback for unknown destinations
    if is_international:
        return {
            "label": destination.strip().title(),
            "misc_pct": 0.09,
            "budget":   {"room": 3800, "food": 1400, "local": 850,  "activity": 4500},
            "standard": {"room": 8800, "food": 2800, "local": 1700, "activity": 9500},
            "luxury":   {"room": 24000,"food": 6200, "local": 4200, "activity": 21000},
        }, False

    return {
        "label": destination.strip().title(),
        "misc_pct": 0.08,
        "budget":   {"room": 1150, "food": 440,  "local": 320,  "activity": 1100},
        "standard": {"room": 3200, "food": 1050, "local": 820,  "activity": 2800},
        "luxury":   {"room": 9500, "food": 2600, "local": 2200, "activity": 7000},
    }, False


@app.route("/api/budget/optimize", methods=["POST"])
def api_optimize_budget():
    payload = request.get_json(silent=True) or {}

    origin = str(payload.get("origin") or "").strip()
    destination = str(payload.get("destination") or "").strip()
    preference = str(payload.get("preference") or "standard").strip().lower()

    try:
        travelers = int(payload.get("travelers") or 0)
        days = int(payload.get("days") or 0)
        total_budget = float(payload.get("total_budget") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "Travelers, days, and total budget must be valid numbers."}), 400

    if not origin or not destination:
        return jsonify({"error": "Please enter both a starting location and a destination."}), 400
    if travelers < 1 or travelers > 50 or days < 1 or days > 60 or total_budget <= 0:
        return jsonify({"error": "Please enter valid positive values for travelers, days, and budget."}), 400
    if preference not in ("budget", "standard", "luxury"):
        return jsonify({"error": "Travel preference must be Budget, Standard, or Luxury."}), 400

    dest_lower = destination.lower()
    is_international = any(hint in dest_lower for hint in INTERNATIONAL_HINTS)

    profile, is_known_destination = _resolve_destination_pricing(destination, is_international)
    rates = profile[preference]
    transit = _estimate_route_transport(origin, destination, preference, is_international)

    rooms = math.ceil(travelers / 2)
    nights = max(0, days - 1) if days == 1 else days - 1

    # Explicit dynamic formulas:
    accommodation = round(rates["room"] * nights * rooms)
    food = round(rates["food"] * travelers * days)
    local_transport = round(rates["local"] * travelers * days)
    activities = round(rates["activity"] * travelers)
    transportation = round(transit["per_person"] * travelers)

    subtotal = accommodation + food + local_transport + activities + transportation
    miscellaneous = round(subtotal * profile["misc_pct"])

    estimated_total = subtotal + miscellaneous
    per_person_cost = round(estimated_total / travelers)
    cost_per_day = round(estimated_total / days)
    remaining_budget = round(total_budget - estimated_total)
    is_over_budget = estimated_total > total_budget
    budget_status = "Over Budget" if is_over_budget else "Within Budget"

    categories = [
        {
            "key": "transportation",
            "label": "Transportation",
            "icon": "🚆",
            "amount": transportation,
            "formula": f"₹{transit['per_person']:,}/person × {travelers} ({transit['mode_label']})",
        },
        {
            "key": "accommodation",
            "label": "Accommodation",
            "icon": "🏨",
            "amount": accommodation,
            "formula": f"₹{rates['room']:,}/night × {nights} night(s) × {rooms} room(s)",
        },
        {
            "key": "food",
            "label": "Food and Drinks",
            "icon": "🍽",
            "amount": food,
            "formula": f"₹{rates['food']:,}/person/day × {travelers} × {days} days",
        },
        {
            "key": "local_transport",
            "label": "Local Transportation",
            "icon": "🚌",
            "amount": local_transport,
            "formula": f"₹{rates['local']:,}/person/day × {travelers} × {days} days",
        },
        {
            "key": "activities",
            "label": "Activities and Sightseeing",
            "icon": "🎟",
            "amount": activities,
            "formula": f"₹{rates['activity']:,}/person × {travelers}",
        },
        {
            "key": "miscellaneous",
            "label": "Miscellaneous Expenses",
            "icon": "🧾",
            "amount": miscellaneous,
            "formula": f"{round(profile['misc_pct'] * 100)}% contingency buffer",
        },
    ]
    for cat in categories:
        cat["percent"] = round((cat["amount"] / estimated_total) * 100, 1) if estimated_total else 0

    suggestions: list[str] = []
    if is_over_budget:
        diff = abs(remaining_budget)
        suggestions.append(
            f"Your estimated cost exceeds your budget by ₹{diff:,}. Consider reducing the trip by 1 day or choosing more economical stays."
        )
    else:
        suggestions.append(
            f"Your plan stays within budget with an estimated ₹{remaining_budget:,} cushion for shopping or emergencies."
        )
    if preference != "budget":
        suggestions.append(
            f"Switching {profile['label']} accommodation to hostels, guesthouses, or 3-star stays could save 25–40%."
        )
    if transportation >= estimated_total * 0.25:
        suggestions.append(
            f"Book {origin} → {profile['label']} ({transit['distance_km']} km) tickets 3–6 weeks ahead to lower fares."
        )
    suggestions.append(
        f"In {profile['label']}, dine at local eateries for lunch and bundle nearby attractions to cut local transport spending."
    )
    if not is_known_destination:
        suggestions.append(
            f"'{destination}' is not in our curated pricing table yet, so general {'international' if is_international else 'Indian'} estimates were used."
        )

    return jsonify({
        "origin": origin,
        "destination": profile["label"],
        "travelers": travelers,
        "days": days,
        "nights": nights,
        "rooms": rooms,
        "preference": preference,
        "user_budget": round(total_budget),
        "estimated_total": estimated_total,
        "per_person_cost": per_person_cost,
        "cost_per_day": cost_per_day,
        "remaining_budget": remaining_budget,
        "is_over_budget": is_over_budget,
        "budget_status": budget_status,
        "is_international_estimate": is_international,
        "is_known_destination": is_known_destination,
        "route_distance_km": transit["distance_km"],
        "transport_mode": transit["mode_label"],
        "distance_source": transit["distance_source"],
        "categories": categories,
        "suggestions": suggestions,
        "disclaimer": (
            "These figures are approximate planning estimates in INR using destination-specific averages and route distances. "
            "They are NOT live airline, train, hotel, or ticket prices."
        ),
    })


# ==============================================================================
# ROUTES — SMART PACKING LIST
# ==============================================================================

@app.route("/api/packing/generate", methods=["POST"])
def api_generate_packing():
    payload = request.get_json(silent=True) or {}

    destination = str(payload.get("destination") or "").strip()
    weather = str(payload.get("weather") or "pleasant").strip().lower()
    travel_type = str(payload.get("travel_type") or "relaxation").strip().lower()
    season = str(payload.get("season") or "spring").strip().lower()

    try:
        days = int(payload.get("days") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "Number of travel days must be a valid integer."}), 400

    if not destination or days < 1 or days > 60:
        return jsonify({"error": "Please enter a destination and between 1 and 60 travel days."}), 400

    tops_count = min(days + 1, 8)
    bottoms_count = max(2, min(math.ceil(days / 2), 5))
    undergarments_count = min(days + 2, 10)
    is_intl = any(h in destination.lower() for h in INTERNATIONAL_HINTS)

    clothing = [
        f"Breathable tops / T-shirts (x{tops_count})",
        f"Pants / shorts / comfortable bottoms (x{bottoms_count})",
        f"Undergarments & socks (x{undergarments_count})",
        "Sleepwear / lounge clothes",
        "Comfortable walking shoes / sneakers",
    ]
    toiletries = [
        "Toothbrush & travel toothpaste",
        "Face wash, moisturizer & lip balm",
        "Deodorant & travel-size body wash / shampoo",
        "Quick-dry travel towel",
        "Tissues & wet wipes",
        "Hand sanitizer",
    ]
    electronics = [
        "Smartphone & charging cable",
        "10,000+ mAh power bank",
        "Universal travel adapter" if is_intl else "Wall charger / multi-port USB plug",
        "Earphones / headphones",
        "Camera & spare SD card (optional)",
    ]
    documents = [
        "Government Photo ID (Aadhaar / Driver's License)",
        "Flight / train tickets & hotel confirmations (digital + printed)",
        "Debit / credit cards & emergency cash",
        "Travel insurance details",
    ]
    if is_intl:
        documents.insert(0, "Passport (6+ months validity) & Visa copies")
        documents.append("Forex card / local currency")

    medicines = [
        "Personal prescription medications",
        "Pain reliever / fever tablets",
        "Motion sickness & stomach-upset tablets",
        "Adhesive bandages & antiseptic wipes",
        "ORS hydration packets",
    ]
    accessories = [
        "Daypack / small backpack",
        "Reusable water bottle",
        "Sunglasses",
        "Zip-lock pouches for wet/dirty laundry",
    ]
    other = [
        "Padlock for luggage / hostel locker",
        "Healthy travel snacks / energy bars",
        "Foldable tote bag for shopping",
    ]

    # Weather & season additions
    if weather in ("cold", "snowy") or season == "winter":
        clothing.extend([
            "Insulated jacket / puffer coat",
            "Thermal innerwear (top & bottom)",
            "Warm fleece sweater / hoodie",
            "Woolen socks, beanie & gloves",
        ])
        accessories.append("Scarf / neck warmer")
    if weather in ("rainy",) or season == "monsoon":
        clothing.append("Waterproof rain jacket / poncho")
        accessories.extend(["Compact windproof umbrella", "Waterproof phone pouch / bag cover"])
    if weather in ("hot", "tropical", "warm") or season == "summer":
        toiletries.append("High-SPF broad-spectrum sunscreen")
        accessories.extend(["Wide-brim hat or cap", "Cooling towel"])
    if season in ("monsoon", "summer") or travel_type == "nature":
        medicines.append("Insect / mosquito repellent spray")

    # Travel type additions
    if travel_type == "beaches":
        clothing.extend(["Swimwear (x2)", "Flip-flops / beach sandals", "Light cover-up / sarong"])
        accessories.append("Microfiber beach towel & waterproof dry bag")
    elif travel_type in ("mountains", "adventure"):
        clothing.append("Sturdy trekking / trail shoes with good grip")
        accessories.extend(["Headlamp / compact flashlight", "Trekking pole or knee support (if hiking)"])
        medicines.append("Blister plasters & muscle relief balm")
    elif travel_type == "historical":
        clothing.append("Modest shawl / scarf for religious or heritage sites")
    elif travel_type == "shopping":
        other.append("Packable extra duffel bag for souvenirs")

    categories = [
        {"id": "clothing", "name": "Clothing", "items": clothing},
        {"id": "toiletries", "name": "Toiletries", "items": toiletries},
        {"id": "electronics", "name": "Electronics", "items": electronics},
        {"id": "documents", "name": "Travel Documents", "items": documents},
        {"id": "medicines", "name": "Medicines & First-Aid", "items": medicines},
        {"id": "accessories", "name": "Accessories", "items": accessories},
        {"id": "other", "name": "Other Essentials", "items": other},
    ]

    return jsonify({
        "destination": destination,
        "days": days,
        "weather": weather,
        "travel_type": travel_type,
        "season": season,
        "categories": categories,
    })


# ==============================================================================
# ROUTES — NEARBY PLACES EXPLORER (OPENSTREETMAP + OVERPASS API)
# ==============================================================================

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
]

CATEGORY_OVERPASS_FILTERS: dict[str, list[str]] = {
    "all_attractions": [
        'node["tourism"~"attraction|museum|gallery|viewpoint|zoo|theme_park"]',
        'way["tourism"~"attraction|museum|viewpoint"]',
        'node["historic"~"monument|fort|palace|castle|memorial|ruins|heritage"]',
        'way["historic"~"monument|fort|palace|castle|memorial"]',
        'node["natural"="beach"]',
        'way["natural"="beach"]',
        'node["leisure"~"park|garden|nature_reserve"]["wikidata"]',
        'way["boundary"="national_park"]',
        'node["amenity"="place_of_worship"]["wikidata"]',
    ],
    "landmarks": [
        'node["tourism"="attraction"]["wikidata"]',
        'way["tourism"="attraction"]["wikidata"]',
        'node["tourism"="attraction"]',
        'node["historic"="monument"]',
        'way["historic"="monument"]',
    ],
    "historical": [
        'node["historic"~"monument|fort|palace|castle|memorial|ruins|archaeological_site|heritage"]',
        'way["historic"~"monument|fort|palace|castle|memorial|ruins"]',
        'node["heritage"]',
    ],
    "religious": [
        'node["amenity"="place_of_worship"]["wikidata"]',
        'way["amenity"="place_of_worship"]["wikidata"]',
        'node["amenity"="place_of_worship"]["tourism"]',
        'node["amenity"="place_of_worship"]',
    ],
    "nature": [
        'node["boundary"="national_park"]',
        'way["boundary"="national_park"]',
        'node["leisure"~"nature_reserve|park|garden"]',
        'way["leisure"~"nature_reserve|park|garden"]',
        'node["natural"~"waterfall|peak|lake"]',
    ],
    "beaches": [
        'node["natural"="beach"]',
        'way["natural"="beach"]',
        'node["tourism"="beach"]',
    ],
    "museums": [
        'node["tourism"~"museum|gallery"]',
        'way["tourism"~"museum|gallery"]',
        'node["amenity"="arts_centre"]',
    ],
    "viewpoints": [
        'node["tourism"="viewpoint"]',
        'node["natural"="peak"]',
        'node["tourism"="attraction"]["viewpoint"]',
    ],
}

# Category aliases -> canonical category keys
CATEGORY_ALIASES: dict[str, str] = {
    "popular": "all_attractions",
    "all": "all_attractions",
    "attraction": "all_attractions",
    "attractions": "all_attractions",
    "landmark": "landmarks",
    "forts": "historical",
    "temples": "religious",
    "park": "nature",
    "parks": "nature",
    "beach": "beaches",
    "museum": "museums",
    "viewpoint": "viewpoints",
}

CATEGORY_DISPLAY_NAMES: dict[str, str] = {
    "landmarks": "Famous Landmarks",
    "historical": "Historical Places & Forts",
    "religious": "Temples & Religious Places",
    "nature": "Parks & Nature",
    "beaches": "Beaches",
    "museums": "Museums & Culture",
    "viewpoints": "Viewpoints",
    "other": "Other Attractions",
}

CATEGORY_PHOTON_QUERIES: dict[str, list[str]] = {
    "all_attractions": ["tourist attraction", "monument", "museum", "temple"],
    "landmarks": ["monument", "landmark", "tourist attraction"],
    "historical": ["fort", "palace", "monument"],
    "religious": ["temple", "church", "mosque"],
    "nature": ["national park", "botanical garden", "park"],
    "beaches": ["beach"],
    "museums": ["museum", "art gallery"],
    "viewpoints": ["viewpoint", "hilltop"],
}

NON_ATTRACTION_TERMS = {
    "neighbourhood", "neighborhood", "suburb", "railway station", "metro station",
    "bus station", "airport", "constituency", "municipal corporation", "ward no",
    "polling", "pin code", "post office", "police station", "shopping mall",
    "supermarket", "restaurant", "cafe", "hotel", "hospital", "school", "college",
    "university", "residential", "apartment", "flyover", "highway", "bridge",
    "district", "tehsil", "taluk", "slum",
}


def _classify_attraction_from_tags(tags: dict[str, str]) -> tuple[str, str, int, bool]:
    """
    Classify and score an OpenStreetMap element for tourist significance.
    Returns (category_key, display_label, rank_score, is_major).
    """
    has_wiki = bool(tags.get("wikidata") or tags.get("wikipedia"))
    has_heritage = bool(tags.get("heritage") or tags.get("unesco"))
    name_lower = (tags.get("name") or "").lower()

    tourism = (tags.get("tourism") or "").lower()
    historic = (tags.get("historic") or "").lower()
    natural = (tags.get("natural") or "").lower()
    leisure = (tags.get("leisure") or "").lower()
    boundary = (tags.get("boundary") or "").lower()
    amenity = (tags.get("amenity") or "").lower()

    wiki_bonus = 30 if has_wiki else 0
    heritage_bonus = 25 if has_heritage else 0

    if natural == "beach" or "beach" in name_lower:
        score = 62 + wiki_bonus
        return "beaches", "Beaches", score, (has_wiki or tourism == "attraction" or "beach" in name_lower)

    if tourism == "viewpoint" or natural == "peak" or "viewpoint" in name_lower or "point" in name_lower and tourism == "attraction":
        score = 58 + wiki_bonus
        return "viewpoints", "Viewpoints", score, (has_wiki or tourism == "viewpoint")

    if tourism in ("museum", "gallery") or amenity == "arts_centre" or "museum" in name_lower:
        score = 82 + wiki_bonus + heritage_bonus
        return "museums", "Museums & Culture", score, True

    if historic in ("monument", "fort", "palace", "castle", "memorial", "ruins", "archaeological_site", "heritage") or any(
        w in name_lower for w in ("fort", "palace", "mahal", "tomb", "memorial", "caves", "heritage")
    ):
        score = 88 + wiki_bonus + heritage_bonus
        return "historical", "Historical Places & Forts", score, True

    if amenity == "place_of_worship" or any(
        w in name_lower for w in ("temple", "mandir", "dargah", "church", "basilica", "mosque", "masjid", "gurudwara", "shrine", "cathedral")
    ):
        is_notable = has_wiki or has_heritage or tourism == "attraction" or any(
            w in name_lower for w in ("temple", "basilica", "dargah", "cathedral", "gurudwara", "jama masjid")
        )
        score = (74 + wiki_bonus + heritage_bonus) if is_notable else 32
        if is_notable:
            return "religious", "Temples & Religious Places", score, True
        return "religious", "Other Attractions", score, False

    if boundary == "national_park" or leisure in ("nature_reserve", "park", "garden") or natural in ("waterfall", "lake") or any(
        w in name_lower for w in ("national park", "botanical", "garden", "sanctuary", "lake", "waterfall")
    ):
        is_notable = has_wiki or boundary == "national_park" or leisure == "nature_reserve" or any(
            w in name_lower for w in ("national park", "botanical", "sanctuary", "cubbon", "lalbagh", "gardens")
        )
        score = (64 + wiki_bonus) if is_notable else 35
        if is_notable:
            return "nature", "Parks & Nature", score, True
        return "nature", "Other Attractions", score, False

    if tourism in ("attraction", "zoo", "theme_park") or has_heritage or has_wiki:
        score = 92 + wiki_bonus + heritage_bonus if (has_wiki or has_heritage) else 45
        if has_wiki or has_heritage:
            return "landmarks", "Famous Landmarks", score, True
        return "other", "Other Attractions", score, False

    return "other", "Other Attractions", 25, False


def _classify_text_attraction(title: str, extract: str = "", osm_key: str = "", osm_value: str = "", has_notability: bool = False) -> tuple[str, str, int, bool] | None:
    """
    Classify and rank a place from Wikipedia/Photon/Nominatim using only real metadata.
    Returns None if the entry is clearly a non-tourist utility/ward/business.
    """
    combined = f"{title} {extract}".lower()
    title_l = title.lower()

    if any(term in title_l for term in ("station", "airport", "constituency", "college", "school", "university", "hospital", "ward", "taluk", "tehsil")):
        return None
    if extract and any(phrase in extract.lower()[:200] for phrase in ("is a neighbourhood", "is a neighborhood", "is a suburb", "is a railway station", "is an assembly constituency", "is a residential")):
        return None
    if osm_key in ("shop", "office", "building", "highway") and osm_value not in ("monument", "museum", "castle", "palace"):
        return None
    if osm_key == "amenity" and osm_value in ("restaurant", "cafe", "fast_food", "bank", "atm", "hospital", "school", "college", "fuel", "parking"):
        return None

    bonus = 25 if has_notability else 0

    if osm_value == "beach" or any(w in title_l for w in ("beach", "cove", "bay")):
        return "beaches", "Beaches", 65 + bonus, True

    if osm_value == "viewpoint" or any(w in combined[:220] for w in ("viewpoint", "scenic overlook", "promenade", "marine drive", "sunset point", "hilltop")):
        return "viewpoints", "Viewpoints", 62 + bonus, True

    if osm_value in ("museum", "gallery") or any(w in title_l for w in ("museum", "sangrahalaya", "gallery", "planetarium")) or "museum" in extract.lower()[:180]:
        return "museums", "Museums & Culture", 84 + bonus, True

    if osm_value in ("monument", "fort", "palace", "castle", "memorial", "ruins") or any(
        w in combined[:220] for w in ("fort", "palace", "mahal", "monument", "memorial", "caves", "mausoleum", "tomb", "unesco", "jantar mantar")
    ):
        return "historical", "Historical Places & Forts", 90 + bonus, True

    if osm_value == "place_of_worship" or any(
        w in combined[:220] for w in ("temple", "mandir", "dargah", "basilica", "cathedral", "church", "mosque", "masjid", "gurudwara", "shrine", "iskcon")
    ):
        is_major = has_notability or any(
            w in title_l for w in ("temple", "mandir", "dargah", "basilica", "cathedral", "mosque", "masjid", "gurudwara")
        )
        if is_major:
            return "religious", "Temples & Religious Places", 75 + bonus, True
        return "religious", "Other Attractions", 34, False

    if osm_key in ("leisure", "boundary") or any(
        w in combined[:220] for w in ("national park", "botanical garden", "wildlife sanctuary", "zoological", "garden", "park", "waterfall", "lake")
    ):
        is_major = has_notability or any(
            w in title_l for w in ("national park", "botanical", "garden", "sanctuary", "zoo", "lake", "park")
        )
        if is_major:
            return "nature", "Parks & Nature", 64 + bonus, True
        return "nature", "Other Attractions", 36, False

    if osm_value in ("attraction", "theme_park", "zoo") or any(
        w in combined[:220] for w in ("landmark", "gateway", "gate", "tower", "arch", "tourist attraction", "statue", "iconic")
    ):
        if has_notability or osm_value == "attraction":
            return "landmarks", "Famous Landmarks", 94 + bonus, True
        return "other", "Other Attractions", 40, False

    if has_notability:
        return "landmarks", "Famous Landmarks", 78, True

    return "other", "Other Attractions", 28, False


def _format_osm_address(tags: dict[str, str]) -> str:
    parts = [
        tags.get("addr:housenumber"),
        tags.get("addr:street"),
        tags.get("addr:suburb") or tags.get("addr:neighbourhood"),
        tags.get("addr:city"),
    ]
    return ", ".join(p for p in parts if p)


def _locate_nearby_center(destination: str) -> dict[str, Any]:
    """Resolve destination coordinates using CITY_COORDINATES first, then Nominatim."""
    key = destination.strip().lower()
    if key in CITY_COORDINATES:
        lat, lon = CITY_COORDINATES[key]
        return {"lat": lat, "lon": lon, "display_name": destination.strip()}
    for known, coords in CITY_COORDINATES.items():
        if re.search(r"\b" + re.escape(known) + r"\b", key):
            return {"lat": coords[0], "lon": coords[1], "display_name": destination.strip()}
    return geocode_place(destination)


_OVERPASS_COOLDOWN_UNTIL = 0.0
OVERPASS_COOLDOWN_SECONDS = 120


def _query_overpass_with_fallback(overpass_ql: str) -> tuple[dict[str, Any] | None, str | None, int]:
    """
    Query verified global Overpass endpoints sequentially (one attempt per endpoint,
    with a short delay between mirrors and a cooldown window so overloaded servers
    are not hammered continuously).
    Returns (osm_json, error_message, http_status).
    """
    global _OVERPASS_COOLDOWN_UNTIL
    now = time.time()
    if now < _OVERPASS_COOLDOWN_UNTIL:
        return None, "OpenStreetMap Overpass servers are in cooldown after recent errors.", 503

    had_rate_limit = False
    had_timeout = False

    for idx, endpoint in enumerate(OVERPASS_ENDPOINTS):
        try:
            data = _http_post_json(endpoint, {"data": overpass_ql}, timeout=12)
            if not isinstance(data, dict) or "elements" not in data:
                raise ValueError("Invalid JSON structure from Overpass server.")
            if data.get("remark") and not data.get("elements"):
                raise RuntimeError(str(data["remark"]))
            _OVERPASS_COOLDOWN_UNTIL = 0.0
            return data, None, 200
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                had_rate_limit = True
            elif exc.code in (502, 503, 504):
                had_timeout = True
        except (TimeoutError, urllib.error.URLError) as exc:
            reason = str(getattr(exc, "reason", exc))
            if "timed out" in reason.lower():
                had_timeout = True
        except (json.JSONDecodeError, ValueError, RuntimeError):
            pass

        if idx < len(OVERPASS_ENDPOINTS) - 1:
            time.sleep(0.5)

    _OVERPASS_COOLDOWN_UNTIL = time.time() + OVERPASS_COOLDOWN_SECONDS
    if had_rate_limit and not had_timeout:
        return None, "OpenStreetMap Overpass servers are rate-limiting requests right now.", 429
    if had_timeout:
        return None, "OpenStreetMap Overpass servers timed out or are busy.", 504
    return None, "Unable to reach OpenStreetMap Overpass servers right now.", 503


def _query_wikipedia_attractions(
    lat: float,
    lon: float,
    radius_m: int,
    category: str,
) -> list[dict[str, Any]]:
    """
    Fetch real documented landmarks & attractions via Wikipedia Geosearch + Extracts + Langlinks
    for tourist significance ranking and real short descriptions.
    """
    gs_radius = min(10000, max(1000, radius_m))
    geo_url = (
        "https://en.wikipedia.org/w/api.php?"
        + urllib.parse.urlencode({
            "action": "query",
            "list": "geosearch",
            "gscoord": f"{lat}|{lon}",
            "gsradius": gs_radius,
            "gslimit": 45,
            "format": "json",
        })
    )
    geo_data = _http_get_json(geo_url, timeout=12)
    items = (geo_data.get("query") or {}).get("geosearch") or []
    if not items:
        return []

    page_ids = [str(item["pageid"]) for item in items if item.get("pageid")]
    details_by_id: dict[str, dict[str, Any]] = {}
    if page_ids:
        detail_url = (
            "https://en.wikipedia.org/w/api.php?"
            + urllib.parse.urlencode({
                "action": "query",
                "pageids": "|".join(page_ids[:45]),
                "prop": "extracts|langlinks",
                "exintro": 1,
                "explaintext": 1,
                "exsentences": 2,
                "lllimit": 50,
                "format": "json",
            })
        )
        try:
            detail_data = _http_get_json(detail_url, timeout=12)
            details_by_id = (detail_data.get("query") or {}).get("pages") or {}
        except Exception:
            details_by_id = {}

    places: list[dict[str, Any]] = []
    for item in items:
        title = (item.get("title") or "").strip()
        ilat = item.get("lat")
        ilon = item.get("lon")
        pid = str(item.get("pageid") or "")
        if not title or ilat is None or ilon is None:
            continue

        page_info = details_by_id.get(pid, {})
        extract = re.sub(r"\s+", " ", (page_info.get("extract") or "")).strip()
        langlinks_count = len(page_info.get("langlinks") or [])
        has_notability = langlinks_count >= 5

        classified = _classify_text_attraction(
            title=title,
            extract=extract,
            has_notability=has_notability,
        )
        if classified is None:
            continue

        cat_key, display_label, score, is_major = classified
        if category != "all_attractions" and cat_key != category:
            continue

        if len(extract) > 190:
            extract = extract[:187].rsplit(" ", 1)[0] + "..."

        dist_km = round(float(item.get("dist", 0)) / 1000.0, 2)
        score += min(30, langlinks_count * 2)

        places.append({
            "name": title,
            "category": display_label,
            "category_key": cat_key,
            "is_major": is_major,
            "rank_score": score,
            "lat": float(ilat),
            "lon": float(ilon),
            "distance_km": dist_km,
            "address": "",
            "description": extract,
            "website": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}",
            "google_maps_url": f"https://www.google.com/maps/dir/?api=1&destination={ilat},{ilon}",
        })

    places.sort(key=lambda p: (1 if p["is_major"] else 0, p["rank_score"], -p["distance_km"]), reverse=True)
    return places[:35]


def _query_photon_attractions(
    lat: float,
    lon: float,
    radius_m: int,
    category: str,
) -> list[dict[str, Any]]:
    """
    Query Komoot Photon OpenStreetMap search for tourist attractions with real OSM tags & addresses.
    """
    terms = CATEGORY_PHOTON_QUERIES.get(category, ["tourist attraction"])
    places: list[dict[str, Any]] = []
    seen: set[str] = set()
    max_km = (radius_m / 1000.0) * 1.15

    for term in terms[:2]:
        url = (
            "https://photon.komoot.io/api/?"
            + urllib.parse.urlencode({
                "q": term,
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "limit": 25,
            })
        )
        data = _http_get_json(url, timeout=12)
        features = data.get("features") if isinstance(data, dict) else None
        if not isinstance(features, list):
            continue

        for feat in features:
            coords = (feat.get("geometry") or {}).get("coordinates") or []
            if len(coords) < 2:
                continue
            plon, plat = float(coords[0]), float(coords[1])
            dist = haversine_km(lat, lon, plat, plon)
            if dist > max_km:
                continue

            props = feat.get("properties") or {}
            name = (props.get("name") or "").strip()
            if not name:
                continue

            osm_key = (props.get("osm_key") or "").lower()
            osm_value = (props.get("osm_value") or "").lower()
            classified = _classify_text_attraction(
                title=name,
                osm_key=osm_key,
                osm_value=osm_value,
                has_notability=(osm_key in ("tourism", "historic") and osm_value in ("attraction", "monument", "museum", "fort", "palace")),
            )
            if classified is None:
                continue

            cat_key, display_label, score, is_major = classified
            if category != "all_attractions" and cat_key != category:
                continue

            dedupe_key = f"{name.lower()}::{round(plat, 3)}"
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)

            addr_parts = [props.get("street"), props.get("district"), props.get("city")]
            address = ", ".join(p for p in addr_parts if p)

            places.append({
                "name": name,
                "category": display_label,
                "category_key": cat_key,
                "is_major": is_major,
                "rank_score": score,
                "lat": plat,
                "lon": plon,
                "distance_km": dist,
                "address": address,
                "description": "",
                "website": "",
                "google_maps_url": f"https://www.google.com/maps/dir/?api=1&destination={plat},{plon}",
            })

    places.sort(key=lambda p: (1 if p["is_major"] else 0, p["rank_score"], -p["distance_km"]), reverse=True)
    return places[:35]


def _query_nominatim_attractions(
    lat: float,
    lon: float,
    radius_m: int,
    category: str,
) -> list[dict[str, Any]]:
    """
    Bounded OpenStreetMap Nominatim search for tourist attractions with real OSM addresses.
    """
    terms = CATEGORY_PHOTON_QUERIES.get(category, ["tourist attraction"])
    dlat = radius_m / 111320.0
    dlon = radius_m / max(1e-6, 111320.0 * math.cos(math.radians(lat)))
    viewbox = f"{lon - dlon:.6f},{lat + dlat:.6f},{lon + dlon:.6f},{lat - dlat:.6f}"

    places: list[dict[str, Any]] = []
    seen: set[str] = set()
    max_km = (radius_m / 1000.0) * 1.15

    for term in terms[:2]:
        url = (
            "https://nominatim.openstreetmap.org/search?"
            + urllib.parse.urlencode({
                "q": term,
                "format": "jsonv2",
                "addressdetails": 1,
                "bounded": 1,
                "viewbox": viewbox,
                "limit": 25,
            })
        )
        raw = _http_get_json(url, timeout=14)
        if not isinstance(raw, list):
            continue

        for item in raw:
            item_lat = item.get("lat")
            item_lon = item.get("lon")
            if item_lat is None or item_lon is None:
                continue
            plat, plon = float(item_lat), float(item_lon)
            dist = haversine_km(lat, lon, plat, plon)
            if dist > max_km:
                continue

            display_name = (item.get("display_name") or "").strip()
            name = (item.get("name") or (display_name.split(",")[0] if display_name else "")).strip()
            if not name:
                continue

            osm_key = (item.get("category") or "").lower()
            osm_value = (item.get("type") or "").lower()
            classified = _classify_text_attraction(
                title=name,
                osm_key=osm_key,
                osm_value=osm_value,
                has_notability=(osm_key in ("tourism", "historic") and osm_value in ("attraction", "monument", "museum", "fort", "palace")),
            )
            if classified is None:
                continue

            cat_key, display_label, score, is_major = classified
            if category != "all_attractions" and cat_key != category:
                continue

            dedupe_key = f"{name.lower()}::{round(plat, 3)}"
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)

            addr_dict = item.get("address") or {}
            addr_parts = [
                addr_dict.get("road"),
                addr_dict.get("suburb") or addr_dict.get("neighbourhood"),
                addr_dict.get("city") or addr_dict.get("town") or addr_dict.get("state_district"),
            ]
            address = ", ".join(p for p in addr_parts if p)

            places.append({
                "name": name,
                "category": display_label,
                "category_key": cat_key,
                "is_major": is_major,
                "rank_score": score,
                "lat": plat,
                "lon": plon,
                "distance_km": dist,
                "address": address,
                "description": "",
                "website": "",
                "google_maps_url": f"https://www.google.com/maps/dir/?api=1&destination={plat},{plon}",
            })

    places.sort(key=lambda p: (1 if p["is_major"] else 0, p["rank_score"], -p["distance_km"]), reverse=True)
    return places[:35]


def _merge_and_rank_attractions(*lists: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge attraction records by name/proximity, keeping richer descriptions/addresses and sorting by relevance."""
    merged: list[dict[str, Any]] = []
    by_name: dict[str, dict[str, Any]] = {}
    for lst in lists:
        for item in lst:
            key = re.sub(r"[^a-z0-9]+", "", item["name"].lower())
            if not key:
                continue
            existing = by_name.get(key)
            if existing is None:
                copy = dict(item)
                by_name[key] = copy
                merged.append(copy)
            else:
                if not existing.get("address") and item.get("address"):
                    existing["address"] = item["address"]
                if not existing.get("description") and item.get("description"):
                    existing["description"] = item["description"]
                if not existing.get("website") and item.get("website"):
                    existing["website"] = item["website"]
                if item.get("is_major"):
                    existing["is_major"] = True
                if item.get("rank_score", 0) > existing.get("rank_score", 0):
                    existing["rank_score"] = item["rank_score"]
                    existing["category"] = item["category"]
                    existing["category_key"] = item["category_key"]

    merged.sort(key=lambda p: (1 if p.get("is_major") else 0, p.get("rank_score", 0), -p.get("distance_km", 0)), reverse=True)
    return merged[:35]


@app.route("/api/nearby")
def api_nearby_places():
    destination = (request.args.get("destination") or "").strip()
    raw_category = (request.args.get("category") or "all_attractions").strip().lower()
    category = CATEGORY_ALIASES.get(raw_category, raw_category)
    search_query = (request.args.get("query") or "").strip().lower()
    force_refresh = (request.args.get("refresh") or "").strip().lower() in ("1", "true", "yes")

    try:
        radius = int(request.args.get("radius") or 5000)
    except (TypeError, ValueError):
        return jsonify({"error": "Search radius must be a valid number in meters."}), 400

    if not destination:
        return jsonify({"error": "Please enter a destination or city to explore nearby attractions."}), 400
    if radius < 1000 or radius > 50000:
        return jsonify({"error": "Search radius must be between 1,000 m (1 km) and 50,000 m (50 km)."}), 400

    valid_categories = set(CATEGORY_OVERPASS_FILTERS.keys())
    if category not in valid_categories:
        return jsonify({"error": f"Unsupported category '{raw_category}'."}), 400

    try:
        center = _locate_nearby_center(destination)
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception as exc:
        return jsonify({"error": f"Unable to locate '{destination}' right now: {exc}"}), 503

    cache_key = f"{destination.lower()}::{category}::{radius}"
    now = time.time()
    cached = _OVERPASS_CACHE.get(cache_key)
    cache_hit = False
    data_source = "overpass"
    fallback_notice = ""

    if not force_refresh and cached and (now - cached[0]) < OVERPASS_TTL_SECONDS:
        places = cached[1]
        cache_hit = True
    else:
        lat, lon = center["lat"], center["lon"]
        base_filters = CATEGORY_OVERPASS_FILTERS[category]
        if radius > 5000:
            node_filters = [flt for flt in base_filters if flt.startswith("node")]
            filters = node_filters or base_filters
            ql_timeout = 28
            ql_limit = 50
        else:
            filters = base_filters
            ql_timeout = 25
            ql_limit = 45

        union_body = ";\n  ".join(f"{flt}(around:{radius},{lat},{lon})" for flt in filters) + ";"
        overpass_ql = (
            f"[out:json][timeout:{ql_timeout}];\n"
            "(\n  " + union_body + "\n);\n"
            f"out center {ql_limit};"
        )

        osm_json, err_msg, err_status = _query_overpass_with_fallback(overpass_ql)
        if osm_json is not None:
            raw_elements = osm_json.get("elements") or []
            seen_names: set[str] = set()
            overpass_places: list[dict[str, Any]] = []

            for elem in raw_elements:
                tags = elem.get("tags") or {}
                name = (tags.get("name") or "").strip()
                if not name:
                    continue

                elem_lat = elem.get("lat") or (elem.get("center") or {}).get("lat")
                elem_lon = elem.get("lon") or (elem.get("center") or {}).get("lon")
                if elem_lat is None or elem_lon is None:
                    continue

                dedupe_key = f"{name.lower()}::{round(float(elem_lat), 4)}"
                if dedupe_key in seen_names:
                    continue
                seen_names.add(dedupe_key)

                cat_key, display_label, score, is_major = _classify_attraction_from_tags(tags)
                if category != "all_attractions" and cat_key != category:
                    continue

                address = _format_osm_address(tags)
                desc = (tags.get("description") or "").strip()
                website = tags.get("website") or tags.get("contact:website") or ""

                overpass_places.append({
                    "name": name,
                    "category": display_label,
                    "category_key": cat_key,
                    "is_major": is_major,
                    "rank_score": score,
                    "lat": float(elem_lat),
                    "lon": float(elem_lon),
                    "distance_km": haversine_km(lat, lon, float(elem_lat), float(elem_lon)),
                    "address": address,
                    "description": desc,
                    "website": website,
                    "google_maps_url": f"https://www.google.com/maps/dir/?api=1&destination={elem_lat},{elem_lon}",
                })

            places = _merge_and_rank_attractions(overpass_places)
            _OVERPASS_CACHE[cache_key] = (now, places)
        else:
            # Free, no-API-key open-data fallback: Wikipedia Geosearch + Photon/Nominatim OSM
            wiki_places: list[dict[str, Any]] = []
            osm_fallback_places: list[dict[str, Any]] = []
            fallback_ok = False

            try:
                wiki_places = _query_wikipedia_attractions(lat, lon, radius, category)
                fallback_ok = True
            except Exception:
                pass

            try:
                osm_fallback_places = _query_photon_attractions(lat, lon, radius, category)
                fallback_ok = True
            except Exception:
                try:
                    osm_fallback_places = _query_nominatim_attractions(lat, lon, radius, category)
                    fallback_ok = True
                except Exception:
                    pass

            combined = _merge_and_rank_attractions(wiki_places, osm_fallback_places)
            if combined:
                places = combined
                data_source = "osm_wikipedia_fallback"
                fallback_notice = (
                    "OpenStreetMap Overpass was busy, so real landmarks and attractions from OpenStreetMap & Wikipedia are shown."
                )
                _OVERPASS_CACHE[cache_key] = (now, places)
            elif fallback_ok:
                places = []
                data_source = "osm_wikipedia_fallback"
                _OVERPASS_CACHE[cache_key] = (now, places)
            else:
                return jsonify({
                    "error": f"{err_msg} Nearby attractions are temporarily unavailable—please try again or adjust the radius/category.",
                    "center": center,
                }), err_status

    filtered_places = places
    if search_query:
        filtered_places = [
            p for p in places
            if search_query in p["name"].lower()
            or search_query in p["category"].lower()
            or search_query in p.get("address", "").lower()
            or search_query in p.get("description", "").lower()
        ]

    major_count = sum(1 for p in filtered_places if p.get("is_major"))
    other_count = len(filtered_places) - major_count

    attribution_map = {
        "overpass": "Attraction data © OpenStreetMap contributors via Overpass API. Only verified map tags are shown.",
        "osm_wikipedia_fallback": "Attraction data via OpenStreetMap & Wikipedia Geosearch (CC BY-SA). Only verified entries are shown.",
    }
    attribution = attribution_map.get(data_source, attribution_map["overpass"])

    radius_km = round(radius / 1000, 1)
    if radius_km.is_integer():
        radius_km = int(radius_km)

    large_search_note = ""
    if radius >= 10000 or len(places) >= 35:
        large_search_note = (
            f"Showing up to {len(places)} top-ranked attractions within {radius_km} km. "
            "Use Filter by Name / Keyword to narrow results."
        )

    return jsonify({
        "destination": destination,
        "center": center,
        "category": category,
        "radius": radius,
        "radius_km": radius_km,
        "cached": cache_hit,
        "source": data_source,
        "fallback_notice": fallback_notice,
        "large_search_note": large_search_note,
        "places": filtered_places,
        "major_count": major_count,
        "other_count": other_count,
        "total_fetched": len(places),
        "count": len(filtered_places),
        "attribution": attribution,
    })


# ==============================================================================
# ROUTES — PROFESSIONAL MULTI-PAGE PDF EXPORT (OFFLINE TRAVEL GUIDE)
# ==============================================================================

_TTF_CACHE: dict[str, dict[str, Any]] = {}


def _load_ttf_font(path: str) -> dict[str, Any] | None:
    """Load and cache TrueType font metrics and cmap format 4 for Unicode PDF rendering (including ₹)."""
    if path in _TTF_CACHE:
        return _TTF_CACHE[path]
    if not os.path.isfile(path):
        return None
    try:
        data = open(path, "rb").read()
        num_tables = struct.unpack(">H", data[4:6])[0]
        tables: dict[str, tuple[int, int]] = {}
        for i in range(num_tables):
            off = 12 + i * 16
            tag = data[off : off + 4].decode("ascii", errors="ignore")
            t_off, t_len = struct.unpack(">II", data[off + 8 : off + 16])
            tables[tag] = (t_off, t_len)

        h_off = tables["head"][0]
        units_per_em = struct.unpack(">H", data[h_off + 18 : h_off + 20])[0]
        xmin, ymin, xmax, ymax = struct.unpack(">hhhh", data[h_off + 36 : h_off + 44])

        hh_off = tables["hhea"][0]
        ascender, descender = struct.unpack(">hh", data[hh_off + 4 : hh_off + 8])
        num_hmetrics = struct.unpack(">H", data[hh_off + 34 : hh_off + 36])[0]

        hm_off = tables["hmtx"][0]
        adv_widths = [
            struct.unpack(">H", data[hm_off + i * 4 : hm_off + i * 4 + 2])[0]
            for i in range(num_hmetrics)
        ]

        c_off = tables["cmap"][0]
        num_sub = struct.unpack(">H", data[c_off + 2 : c_off + 4])[0]
        fmt4_off = None
        for i in range(num_sub):
            plat, enc, sub_off = struct.unpack(">HHI", data[c_off + 4 + i * 8 : c_off + 12 + i * 8])
            if plat == 3 and enc == 1:
                fmt4_off = c_off + sub_off
                break
        if fmt4_off is None:
            return None

        seg_count = struct.unpack(">H", data[fmt4_off + 6 : fmt4_off + 8])[0] // 2
        end_codes = struct.unpack(f">{seg_count}H", data[fmt4_off + 14 : fmt4_off + 14 + seg_count * 2])
        start_pos = fmt4_off + 16 + seg_count * 2
        start_codes = struct.unpack(f">{seg_count}H", data[start_pos : start_pos + seg_count * 2])
        delta_pos = start_pos + seg_count * 2
        id_deltas = struct.unpack(f">{seg_count}h", data[delta_pos : delta_pos + seg_count * 2])
        range_pos = delta_pos + seg_count * 2
        id_ranges = struct.unpack(f">{seg_count}H", data[range_pos : range_pos + seg_count * 2])

        char_to_gid: dict[int, int] = {}
        for s in range(seg_count):
            sc, ec, delta, roff = start_codes[s], end_codes[s], id_deltas[s], id_ranges[s]
            if sc == 0xFFFF:
                break
            for cp in range(sc, ec + 1):
                if roff == 0:
                    gid = (cp + delta) & 0xFFFF
                else:
                    addr = range_pos + s * 2 + roff + (cp - sc) * 2
                    val = struct.unpack(">H", data[addr : addr + 2])[0]
                    gid = (val + delta) & 0xFFFF if val else 0
                if gid:
                    char_to_gid[cp] = gid

        scale = 1000.0 / float(units_per_em)
        info = {
            "path": path,
            "compressed": zlib.compress(data),
            "raw_len": len(data),
            "units_per_em": units_per_em,
            "ascender": round(ascender * scale),
            "descender": round(descender * scale),
            "bbox": [round(xmin * scale), round(ymin * scale), round(xmax * scale), round(ymax * scale)],
            "widths": [round(w * scale) for w in adv_widths],
            "char_to_gid": char_to_gid,
        }
        _TTF_CACHE[path] = info
        return info
    except Exception:
        return None


class WanderWisePDFBuilder:
    """
    Pure-Python PDF 1.4 builder producing multi-page travel guide PDFs
    with embedded TrueType Unicode fonts (supporting ₹) and automatic pagination.
    """

    PAGE_W = 595.0
    PAGE_H = 842.0
    MARGIN = 42.0
    CONTENT_W = 511.0  # PAGE_W - 2 * MARGIN
    FOOTER_Y = 30.0
    BOTTOM_LIMIT = 56.0
    TOP_START_Y = 768.0

    def __init__(self) -> None:
        self.regular = _load_ttf_font(r"C:\Windows\Fonts\arial.ttf")
        self.bold = _load_ttf_font(r"C:\Windows\Fonts\arialbd.ttf") or self.regular
        self.use_ttf = self.regular is not None and self.bold is not None
        self.used_gids: dict[str, dict[int, int]] = {"F1": {32: 3}, "F2": {32: 3}}
        if self.use_ttf:
            self.used_gids["F1"] = {self.regular["char_to_gid"].get(32, 3): 32}
            self.used_gids["F2"] = {self.bold["char_to_gid"].get(32, 3): 32}
        self.pages: list[list[str]] = []
        self.cur_cmds: list[str] = []
        self.y = self.TOP_START_Y
        self.header_title = "WanderWise Travel Guide"

    def _clean_text(self, text: Any) -> str:
        s = str(text or "")
        replacements = {
            "\u2192": "->",
            "\u2022": "-",
            "\u2013": "-",
            "\u2014": "-",
            "\u2018": "'",
            "\u2019": "'",
            "\u201c": '"',
            "\u201d": '"',
            "\u00a0": " ",
        }
        for k, v in replacements.items():
            if not self.use_ttf and k in ("\u2192", "\u2022"):
                s = s.replace(k, v)
        if not self.use_ttf:
            s = s.replace("₹", "Rs. ")
        # Strip characters outside BMP or unsupported by embedded font cmap
        out: list[str] = []
        for ch in s:
            cp = ord(ch)
            if cp == 10 or cp == 13:
                out.append(" ")
            elif self.use_ttf:
                if cp in self.regular["char_to_gid"] and cp in self.bold["char_to_gid"]:
                    out.append(ch)
                elif cp < 127 and cp >= 32:
                    out.append(ch)
            else:
                if 32 <= cp <= 126:
                    out.append(ch)
        return "".join(out)

    def _text_width(self, text: str, font_key: str, size: float) -> float:
        cleaned = self._clean_text(text)
        if not self.use_ttf:
            return len(cleaned) * size * 0.52
        font = self.bold if font_key == "F2" else self.regular
        c2g = font["char_to_gid"]
        widths = font["widths"]
        default_w = widths[0] if widths else 500
        total = 0
        for ch in cleaned:
            gid = c2g.get(ord(ch), c2g.get(32, 3))
            total += widths[gid] if gid < len(widths) else default_w
        return total * size / 1000.0

    def wrap_text(self, text: str, font_key: str, size: float, max_width: float) -> list[str]:
        cleaned = self._clean_text(text).strip()
        if not cleaned:
            return []
        words = cleaned.split(" ")
        lines: list[str] = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip() if current else word
            if self._text_width(candidate, font_key, size) <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                if self._text_width(word, font_key, size) <= max_width:
                    current = word
                else:
                    # Hard-break very long tokens (like URLs)
                    chunk = ""
                    for ch in word:
                        if self._text_width(chunk + ch, font_key, size) <= max_width:
                            chunk += ch
                        else:
                            if chunk:
                                lines.append(chunk)
                            chunk = ch
                    current = chunk
        if current:
            lines.append(current)
        return lines

    def _encode_pdf_str(self, text: str, font_key: str) -> str:
        cleaned = self._clean_text(text)
        if not self.use_ttf:
            escaped = cleaned.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            return f"({escaped})"
        font = self.bold if font_key == "F2" else self.regular
        c2g = font["char_to_gid"]
        used = self.used_gids[font_key]
        hex_parts: list[str] = []
        for ch in cleaned:
            cp = ord(ch)
            gid = c2g.get(cp, c2g.get(32, 3))
            used[gid] = cp if gid in used or cp in c2g else 32
            hex_parts.append(f"{gid:04X}")
        return "<" + "".join(hex_parts) + ">"

    def _draw_rect(self, x: float, y: float, w: float, h: float, fill_rgb: tuple[float, float, float] | None = None, stroke_rgb: tuple[float, float, float] | None = None, line_w: float = 0.8) -> None:
        cmds: list[str] = ["q"]
        if fill_rgb is not None:
            cmds.append(f"{fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg")
        if stroke_rgb is not None:
            cmds.append(f"{stroke_rgb[0]:.3f} {stroke_rgb[1]:.3f} {stroke_rgb[2]:.3f} RG {line_w:.2f} w")
        cmds.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re")
        if fill_rgb is not None and stroke_rgb is not None:
            cmds.append("B")
        elif fill_rgb is not None:
            cmds.append("f")
        else:
            cmds.append("S")
        cmds.append("Q")
        self.cur_cmds.append(" ".join(cmds))

    def _draw_text(self, x: float, y: float, text: str, font_key: str = "F1", size: float = 10.5, rgb: tuple[float, float, float] = (0.12, 0.16, 0.24)) -> None:
        encoded = self._encode_pdf_str(text, font_key)
        self.cur_cmds.append(
            f"BT /{font_key} {size:.1f} Tf {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg 1 0 0 1 {x:.2f} {y:.2f} Tm {encoded} Tj ET"
        )

    def start_page(self, is_cover: bool = False) -> None:
        if self.cur_cmds:
            self.pages.append(self.cur_cmds)
        self.cur_cmds = []
        if not is_cover:
            # Consistent running header on interior pages
            self._draw_rect(0, self.PAGE_H - 44, self.PAGE_W, 44, fill_rgb=(0.04, 0.09, 0.18))
            self._draw_rect(0, self.PAGE_H - 47, self.PAGE_W, 3, fill_rgb=(0.26, 0.91, 0.83))
            self._draw_text(self.MARGIN, self.PAGE_H - 28, "WANDERWISE", "F2", 11, (0.26, 0.91, 0.83))
            title_short = self._clean_text(self.header_title)[:65]
            self._draw_text(self.MARGIN + 95, self.PAGE_H - 28, f"|  {title_short}", "F1", 10, (0.88, 0.94, 0.98))
            self.y = self.TOP_START_Y
        else:
            self.y = self.PAGE_H - self.MARGIN

    def ensure_space(self, needed_h: float) -> None:
        if self.y - needed_h < self.BOTTOM_LIMIT:
            self.start_page(is_cover=False)

    def draw_section_heading(self, title: str) -> None:
        self.ensure_space(42)
        self.y -= 6
        self._draw_rect(self.MARGIN, self.y - 4, 4, 18, fill_rgb=(0.05, 0.65, 0.65))
        self._draw_text(self.MARGIN + 12, self.y, title, "F2", 13.5, (0.04, 0.14, 0.25))
        self._draw_rect(self.MARGIN, self.y - 10, self.CONTENT_W, 0.8, fill_rgb=(0.82, 0.89, 0.94))
        self.y -= 24

    def draw_cover_page(self, plan: dict[str, Any]) -> None:
        self.start_page(is_cover=True)
        # Hero cover header
        self._draw_rect(0, 610, self.PAGE_W, 232, fill_rgb=(0.04, 0.09, 0.18))
        self._draw_rect(0, 604, self.PAGE_W, 6, fill_rgb=(0.26, 0.91, 0.83))

        self._draw_text(self.MARGIN, 795, "WANDERWISE", "F2", 16, (0.26, 0.91, 0.83))
        self._draw_text(self.MARGIN, 777, "AI-POWERED SMART TRAVEL PLANNER  •  OFFLINE TRAVEL GUIDE", "F1", 9, (0.72, 0.84, 0.94))

        trip_title = plan.get("title") or f"{plan.get('days', 1)}-Day {plan.get('destination', 'Travel')} Trip"
        title_lines = self.wrap_text(trip_title, "F2", 24, self.CONTENT_W)
        ty = 730.0
        for line in title_lines[:2]:
            self._draw_text(self.MARGIN, ty, line, "F2", 24, (1.0, 1.0, 1.0))
            ty -= 30

        origin = (plan.get("origin") or "").strip()
        dest = (plan.get("destination") or "Destination").strip()
        route_text = f"Route: {origin} → {dest}" if origin else f"Destination: {dest}"
        self._draw_text(self.MARGIN, ty - 6, route_text, "F2", 13, (0.62, 0.96, 0.91))
        dates = plan.get("dates") or "Flexible Dates"
        source = plan.get("source") or "Trip Planner"
        self._draw_text(self.MARGIN, ty - 28, f"Travel Dates: {dates}   |   Source: {source}", "F1", 10.5, (0.85, 0.92, 0.98))

        # Summary grid card
        self.y = 570.0
        self._draw_text(self.MARGIN, self.y, "TRIP OVERVIEW", "F2", 12, (0.04, 0.14, 0.25))
        self.y -= 14

        budget_val = plan.get("budget") or 0
        est_val = plan.get("estimatedTotal") or 0
        rows = [
            ("Destination", dest),
            ("Starting Location", origin or "Not specified"),
            ("Travel Dates", dates),
            ("Duration", f"{plan.get('days', 1)} Day(s)"),
            ("Travellers", f"{plan.get('travelers', 1)} Traveller(s)"),
            ("Target Budget", f"₹{int(budget_val):,}" if budget_val else "Not specified"),
            ("Estimated Expenses", f"~₹{int(est_val):,} (approximate)" if est_val else "See itinerary details"),
            ("Generated On", datetime.now().strftime("%d %b %Y, %I:%M %p")),
        ]
        row_h = 26.0
        table_h = len(rows) * row_h
        self._draw_rect(self.MARGIN, self.y - table_h, self.CONTENT_W, table_h, fill_rgb=(0.97, 0.99, 1.0), stroke_rgb=(0.78, 0.87, 0.92))
        for idx, (label, val) in enumerate(rows):
            ry = self.y - (idx + 1) * row_h
            if idx % 2 == 1:
                self._draw_rect(self.MARGIN + 1, ry + 1, self.CONTENT_W - 2, row_h - 1, fill_rgb=(0.93, 0.97, 0.99))
            self._draw_text(self.MARGIN + 14, ry + 8, label, "F2", 10, (0.18, 0.28, 0.38))
            self._draw_text(self.MARGIN + 185, ry + 8, val, "F1", 10.5, (0.08, 0.12, 0.18))

        self.y -= (table_h + 26)

        # Offline Access Notice Box
        notice_lines = self.wrap_text(
            "This travel guide PDF is designed for offline access while travelling. "
            "Your day-wise itinerary, attractions, cost estimates, packing checklist, and personal notes are stored right inside this file. "
            "Note: Live weather updates, interactive maps, and external flight/hotel/train booking links require an internet connection.",
            "F1", 9.5, self.CONTENT_W - 28
        )
        box_h = 34 + len(notice_lines) * 14
        self._draw_rect(self.MARGIN, self.y - box_h, self.CONTENT_W, box_h, fill_rgb=(0.92, 0.98, 0.97), stroke_rgb=(0.05, 0.65, 0.65), line_w=1.0)
        self._draw_text(self.MARGIN + 14, self.y - 18, "OFFLINE ACCESS & IMPORTANT NOTE", "F2", 10, (0.03, 0.42, 0.45))
        ny = self.y - 34
        for nline in notice_lines:
            self._draw_text(self.MARGIN + 14, ny, nline, "F1", 9.5, (0.12, 0.22, 0.28))
            ny -= 14

        self.y -= (box_h + 22)
        self._draw_text(self.MARGIN, self.y, "INCLUDED IN THIS GUIDE", "F2", 11, (0.04, 0.14, 0.25))
        toc_items = ["• Day-by-Day Morning, Afternoon & Evening Schedule"]
        if plan.get("attractions") or plan.get("foodSuggestions"):
            toc_items.append("• Highlighted Attractions & Local Food Suggestions")
        if plan.get("costBreakdown"):
            toc_items.append("• Approximate Cost Breakdown (INR)")
        if plan.get("transportationInfo") or plan.get("accommodationInfo"):
            toc_items.append("• Transportation & Accommodation Guidance")
        if plan.get("travelTips") or plan.get("notes"):
            toc_items.append("• Travel Tips & Personal Notes")
        if plan.get("packingChecklist"):
            toc_items.append("• Packing Checklist")
        ty2 = self.y - 18
        for item in toc_items:
            self._draw_text(self.MARGIN + 8, ty2, item, "F1", 10, (0.2, 0.3, 0.4))
            ty2 -= 15

    def build(self, plan: dict[str, Any]) -> bytes:
        dest = (plan.get("destination") or "Trip").strip()
        days = int(plan.get("days") or 1)
        self.header_title = plan.get("title") or f"{days}-Day {dest} Trip"

        # Cover page
        self.draw_cover_page(plan)

        # Page 2+: Itinerary & details
        self.start_page(is_cover=False)

        # 1. Day-by-Day Itinerary
        day_plans = plan.get("dayPlans") or []
        if day_plans:
            self.draw_section_heading("Day-by-Day Travel Itinerary")
            for dp in day_plans:
                day_num = dp.get("day", "")
                d_title = dp.get("title") or f"Day {day_num} Schedule"
                daily_b = dp.get("dailyBudget")
                header_str = f"Day {day_num}: {d_title}"
                if daily_b:
                    header_str += f"  (Est. Daily Budget: ₹{int(daily_b):,})"

                rows_to_draw: list[tuple[str, list[str]]] = []
                for slot_label, slot_key in [("Morning", "morning"), ("Afternoon", "afternoon"), ("Evening", "evening")]:
                    val = (dp.get(slot_key) or "").strip()
                    if val:
                        rows_to_draw.append((slot_label, self.wrap_text(val, "F1", 9.8, self.CONTENT_W - 102)))
                if not rows_to_draw and dp.get("summary"):
                    rows_to_draw.append(("Plan", self.wrap_text(dp["summary"], "F1", 9.8, self.CONTENT_W - 102)))

                total_text_lines = sum(len(lines) for _, lines in rows_to_draw)
                card_h = 34 + total_text_lines * 14 + max(0, len(rows_to_draw) - 1) * 4 + 8
                self.ensure_space(card_h + 10)

                # Card container + header bar
                self._draw_rect(self.MARGIN, self.y - card_h, self.CONTENT_W, card_h, fill_rgb=(0.98, 0.995, 1.0), stroke_rgb=(0.76, 0.87, 0.93))
                self._draw_rect(self.MARGIN, self.y - 24, self.CONTENT_W, 24, fill_rgb=(0.08, 0.22, 0.36))
                self._draw_text(self.MARGIN + 12, self.y - 16, header_str, "F2", 10.5, (0.26, 0.91, 0.83))

                cy = self.y - 40
                for label, lines in rows_to_draw:
                    self._draw_text(self.MARGIN + 12, cy, f"{label}:", "F2", 9.8, (0.05, 0.45, 0.50))
                    for line in lines:
                        self._draw_text(self.MARGIN + 84, cy, line, "F1", 9.8, (0.14, 0.18, 0.24))
                        cy -= 14
                    cy -= 4

                self.y -= (card_h + 12)

        # 2. Places & Local Food
        attractions = [str(a).strip() for a in (plan.get("attractions") or []) if str(a).strip()]
        foods = [str(f).strip() for f in (plan.get("foodSuggestions") or []) if str(f).strip()]
        if attractions or foods:
            self.draw_section_heading("Places to Visit & Local Food")
            if attractions:
                self._draw_text(self.MARGIN, self.y, "Key Attractions & Landmarks:", "F2", 10.5, (0.04, 0.14, 0.25))
                self.y -= 16
                for attr in attractions:
                    for idx, line in enumerate(self.wrap_text(attr, "F1", 10, self.CONTENT_W - 22)):
                        self.ensure_space(16)
                        prefix = "• " if idx == 0 else "  "
                        self._draw_text(self.MARGIN + 10, self.y, prefix + line, "F1", 10, (0.14, 0.18, 0.24))
                        self.y -= 14
                self.y -= 6
            if foods:
                self.ensure_space(28)
                self._draw_text(self.MARGIN, self.y, "Must-Try Local Food:", "F2", 10.5, (0.04, 0.14, 0.25))
                self.y -= 16
                food_line = ", ".join(foods)
                for line in self.wrap_text(food_line, "F1", 10, self.CONTENT_W - 14):
                    self.ensure_space(16)
                    self._draw_text(self.MARGIN + 10, self.y, line, "F1", 10, (0.14, 0.18, 0.24))
                    self.y -= 14
                self.y -= 8

        # 3. Cost Breakdown Table
        cost_rows = plan.get("costBreakdown") or []
        if cost_rows:
            self.draw_section_heading("Estimated Cost Breakdown (INR)")
            row_h = 24.0
            total_amt = plan.get("estimatedTotal") or sum(int(c.get("amount") or 0) for c in cost_rows)
            table_rows = len(cost_rows) + 2  # header + items + total
            self.ensure_space(table_rows * row_h + 24)

            # Header
            self._draw_rect(self.MARGIN, self.y - row_h, self.CONTENT_W, row_h, fill_rgb=(0.04, 0.09, 0.18))
            self._draw_text(self.MARGIN + 12, self.y - 16, "Expense Category", "F2", 10, (1, 1, 1))
            self._draw_text(self.MARGIN + self.CONTENT_W - 110, self.y - 16, "Estimated Cost", "F2", 10, (0.26, 0.91, 0.83))
            self.y -= row_h

            for idx, item in enumerate(cost_rows):
                self.ensure_space(row_h)
                bg = (0.95, 0.98, 1.0) if idx % 2 == 0 else (1.0, 1.0, 1.0)
                self._draw_rect(self.MARGIN, self.y - row_h, self.CONTENT_W, row_h, fill_rgb=bg, stroke_rgb=(0.85, 0.90, 0.94))
                self._draw_text(self.MARGIN + 12, self.y - 16, str(item.get("label") or "Expense"), "F1", 10, (0.14, 0.18, 0.24))
                amt = int(item.get("amount") or 0)
                self._draw_text(self.MARGIN + self.CONTENT_W - 110, self.y - 16, f"~₹{amt:,}", "F1", 10, (0.14, 0.18, 0.24))
                self.y -= row_h

            # Total row
            self._draw_rect(self.MARGIN, self.y - row_h, self.CONTENT_W, row_h, fill_rgb=(0.88, 0.96, 0.95), stroke_rgb=(0.05, 0.65, 0.65))
            self._draw_text(self.MARGIN + 12, self.y - 16, "Total Estimated Cost", "F2", 10.5, (0.04, 0.14, 0.25))
            self._draw_text(self.MARGIN + self.CONTENT_W - 110, self.y - 16, f"~₹{int(total_amt):,}", "F2", 10.5, (0.03, 0.42, 0.45))
            self.y -= (row_h + 10)

            disclaimer = plan.get("disclaimer") or "All prices are approximate planning estimates in INR, not live booking prices."
            for line in self.wrap_text(disclaimer, "F1", 9, self.CONTENT_W):
                self.ensure_space(14)
                self._draw_text(self.MARGIN, self.y, line, "F1", 9, (0.35, 0.42, 0.5))
                self.y -= 13
            self.y -= 6

        # 4. Transportation & Accommodation
        trans_info = (plan.get("transportationInfo") or "").strip()
        accomm_info = (plan.get("accommodationInfo") or "").strip()
        if trans_info or accomm_info:
            self.draw_section_heading("Transportation & Accommodation")
            if trans_info:
                self._draw_text(self.MARGIN, self.y, "Transportation:", "F2", 10.5, (0.04, 0.14, 0.25))
                self.y -= 15
                for line in self.wrap_text(trans_info, "F1", 10, self.CONTENT_W - 10):
                    self.ensure_space(16)
                    self._draw_text(self.MARGIN + 8, self.y, line, "F1", 10, (0.14, 0.18, 0.24))
                    self.y -= 14
                self.y -= 6
            if accomm_info:
                self.ensure_space(28)
                self._draw_text(self.MARGIN, self.y, "Accommodation:", "F2", 10.5, (0.04, 0.14, 0.25))
                self.y -= 15
                for line in self.wrap_text(accomm_info, "F1", 10, self.CONTENT_W - 10):
                    self.ensure_space(16)
                    self._draw_text(self.MARGIN + 8, self.y, line, "F1", 10, (0.14, 0.18, 0.24))
                    self.y -= 14
                self.y -= 6

        # 5. Travel Tips & Personal Notes
        tips = [str(t).strip() for t in (plan.get("travelTips") or []) if str(t).strip()]
        notes = (plan.get("notes") or "").strip()
        if tips or notes:
            self.draw_section_heading("Travel Tips & Personal Notes")
            for tip in tips:
                for idx, line in enumerate(self.wrap_text(tip, "F1", 10, self.CONTENT_W - 22)):
                    self.ensure_space(16)
                    prefix = "• " if idx == 0 else "  "
                    self._draw_text(self.MARGIN + 8, self.y, prefix + line, "F1", 10, (0.14, 0.18, 0.24))
                    self.y -= 14
            if notes:
                self.y -= 4
                self.ensure_space(28)
                self._draw_text(self.MARGIN, self.y, "Personal Notes:", "F2", 10.5, (0.04, 0.14, 0.25))
                self.y -= 15
                for line in self.wrap_text(notes, "F1", 10, self.CONTENT_W - 12):
                    self.ensure_space(16)
                    self._draw_text(self.MARGIN + 8, self.y, line, "F1", 10, (0.14, 0.18, 0.24))
                    self.y -= 14
            self.y -= 6

        # 6. Packing Checklist (if available)
        packing = plan.get("packingChecklist") or []
        if packing:
            self.draw_section_heading("Packing Checklist")
            for cat in packing:
                cat_name = str(cat.get("name") or cat.get("category") or "Items")
                items = cat.get("items") or []
                if not items:
                    continue
                self.ensure_space(28)
                self._draw_text(self.MARGIN, self.y, f"{cat_name}:", "F2", 10.5, (0.04, 0.14, 0.25))
                self.y -= 15
                for item in items:
                    if isinstance(item, dict):
                        mark = "[x]" if item.get("packed") else "[ ]"
                        text = str(item.get("text") or "")
                    else:
                        mark = "[ ]"
                        text = str(item)
                    for idx, line in enumerate(self.wrap_text(f"{mark} {text}", "F1", 9.8, self.CONTENT_W - 20)):
                        self.ensure_space(15)
                        self._draw_text(self.MARGIN + 10, self.y, line, "F1", 9.8, (0.14, 0.18, 0.24))
                        self.y -= 13.5
                self.y -= 4

        # 7. Travel Diary Memories (if saved trip has entries)
        diary = plan.get("diaryEntries") or []
        if diary:
            self.draw_section_heading("Travel Diary & Memories")
            for entry in diary:
                title_e = f"{entry.get('date', '')} — {entry.get('title', 'Memory')}".strip(" —")
                self.ensure_space(30)
                self._draw_text(self.MARGIN + 6, self.y, title_e, "F2", 10, (0.05, 0.45, 0.50))
                self.y -= 14
                for line in self.wrap_text(str(entry.get("text") or ""), "F1", 9.8, self.CONTENT_W - 18):
                    self.ensure_space(15)
                    self._draw_text(self.MARGIN + 12, self.y, line, "F1", 9.8, (0.14, 0.18, 0.24))
                    self.y -= 13.5
                self.y -= 6

        if self.cur_cmds:
            self.pages.append(self.cur_cmds)

        # Add consistent footer + Page X of Y to every page
        total_pages = len(self.pages)
        rendered_pages: list[str] = []
        for idx, cmds in enumerate(self.pages, start=1):
            self.cur_cmds = list(cmds)
            self._draw_rect(self.MARGIN, self.FOOTER_Y + 14, self.CONTENT_W, 0.7, fill_rgb=(0.82, 0.89, 0.94))
            self._draw_text(self.MARGIN, self.FOOTER_Y, "Generated by WanderWise  •  Offline Travel Guide", "F1", 8.5, (0.4, 0.48, 0.56))
            page_label = f"Page {idx} of {total_pages}"
            pw = self._text_width(page_label, "F2", 8.5)
            self._draw_text(self.PAGE_W - self.MARGIN - pw, self.FOOTER_Y, page_label, "F2", 8.5, (0.18, 0.28, 0.38))
            rendered_pages.append("\n".join(self.cur_cmds))

        return self._serialize_pdf(rendered_pages)

    def _build_tounicode_cmap(self, gid_to_cp: dict[int, int]) -> bytes:
        pairs = sorted(gid_to_cp.items())
        lines = [
            "/CIDInit /ProcSet findresource begin",
            "12 dict begin",
            "begincmap",
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
            "/CMapName /Adobe-Identity-UCS def",
            "/CMapType 2 def",
            "1 begincodespacerange",
            "<0000> <FFFF>",
            "endcodespacerange",
        ]
        # bfchar blocks accept up to 100 entries each
        for start in range(0, len(pairs), 100):
            chunk = pairs[start : start + 100]
            lines.append(f"{len(chunk)} beginbfchar")
            for gid, cp in chunk:
                lines.append(f"<{gid:04X}> <{cp:04X}>")
            lines.append("endbfchar")
        lines.extend(["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"])
        return ("\n".join(lines) + "\n").encode("ascii")

    def _build_w_array(self, font: dict[str, Any], gids: list[int]) -> str:
        widths = font["widths"]
        default_w = widths[0] if widths else 500
        entries = [f"{g} [{widths[g] if g < len(widths) else default_w}]" for g in sorted(set(gids))]
        return "[" + " ".join(entries) + "]"

    def _serialize_pdf(self, page_streams: list[str]) -> bytes:
        objects: list[bytes] = []

        def add_obj(content: bytes) -> int:
            objects.append(content)
            return len(objects)

        # Reserve obj 1 (Catalog) and obj 2 (Pages)
        add_obj(b"")
        add_obj(b"")

        if self.use_ttf:
            font_obj_ids: dict[str, int] = {}
            for key, font, ps_name in [
                ("F1", self.regular, "ArialMT"),
                ("F2", self.bold, "Arial-BoldMT"),
            ]:
                font_stream_id = add_obj(
                    f"<< /Length {len(font['compressed'])} /Length1 {font['raw_len']} /Filter /FlateDecode >>\nstream\n".encode("ascii")
                    + font["compressed"]
                    + b"\nendstream"
                )
                bbox = font["bbox"]
                desc_id = add_obj(
                    (
                        f"<< /Type /FontDescriptor /FontName /{ps_name} /Flags 32 "
                        f"/FontBBox [{bbox[0]} {bbox[1]} {bbox[2]} {bbox[3]}] /ItalicAngle 0 "
                        f"/Ascent {font['ascender']} /Descent {font['descender']} /CapHeight {font['ascender']} "
                        f"/StemV 80 /FontFile2 {font_stream_id} 0 R >>"
                    ).encode("ascii")
                )
                w_str = self._build_w_array(font, list(self.used_gids[key].keys()))
                cid_id = add_obj(
                    (
                        f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{ps_name} "
                        f"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
                        f"/FontDescriptor {desc_id} 0 R /DW 500 /W {w_str} /CIDToGIDMap /Identity >>"
                    ).encode("ascii")
                )
                cmap_bytes = zlib.compress(self._build_tounicode_cmap(self.used_gids[key]))
                tounicode_id = add_obj(
                    f"<< /Length {len(cmap_bytes)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
                    + cmap_bytes
                    + b"\nendstream"
                )
                type0_id = add_obj(
                    (
                        f"<< /Type /Font /Subtype /Type0 /BaseFont /{ps_name} "
                        f"/Encoding /Identity-H /DescendantFonts [{cid_id} 0 R] /ToUnicode {tounicode_id} 0 R >>"
                    ).encode("ascii")
                )
                font_obj_ids[key] = type0_id
            resources_str = f"<< /Font << /F1 {font_obj_ids['F1']} 0 R /F2 {font_obj_ids['F2']} 0 R >> >>"
        else:
            f1_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
            f2_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
            resources_str = f"<< /Font << /F1 {f1_id} 0 R /F2 {f2_id} 0 R >> >>"

        page_ids: list[int] = []
        for stream_str in page_streams:
            compressed = zlib.compress(stream_str.encode("latin-1", errors="replace"))
            content_id = add_obj(
                f"<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
                + compressed
                + b"\nendstream"
            )
            page_id = add_obj(
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {int(self.PAGE_W)} {int(self.PAGE_H)}] "
                    f"/Resources {resources_str} /Contents {content_id} 0 R >>"
                ).encode("ascii")
            )
            page_ids.append(page_id)

        kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objects[1] = f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_ids)} >>".encode("ascii")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for idx, obj in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{idx} 0 obj\n".encode("ascii"))
            out.extend(obj)
            out.extend(b"\nendobj\n")

        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        out.extend(
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
        )
        return bytes(out)


def _sanitize_pdf_filename(plan: dict[str, Any]) -> str:
    dest = re.sub(r"[^A-Za-z0-9]+", "_", str(plan.get("destination") or "Trip")).strip("_") or "Trip"
    days = int(plan.get("days") or 1)
    return f"WanderWise_{dest}_{days}_Day_Trip.pdf"


@app.route("/api/export-pdf", methods=["POST"])
def api_export_pdf():
    try:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "Invalid JSON request body for PDF export."}), 400

        destination = str(payload.get("destination") or "").strip()
        day_plans = payload.get("dayPlans")
        if not destination and not day_plans:
            return jsonify({"error": "Cannot export an empty travel plan. Please generate or select a trip first."}), 400

        builder = WanderWisePDFBuilder()
        pdf_bytes = builder.build(payload)
        filename = _sanitize_pdf_filename(payload)

        return Response(
            pdf_bytes,
            status=200,
            mimetype="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )
    except Exception as exc:
        return jsonify({"error": f"Failed to generate PDF: {exc}"}), 500


# ==============================================================================
# LIVE TRANSPORT AVAILABILITY CHECKER (TRAINS, BUSES, FLIGHTS)
# ==============================================================================

_TRANSPORT_RATE_LIMITS: dict[str, deque[float]] = {}
_AMADEUS_TOKEN_CACHE: dict[str, Any] = {"token": None, "expires_at": 0.0, "base_url": ""}

# City-to-station/airport reference table used ONLY for resolving query codes and
# generating accurate official external search URLs (never for faking schedules/fares).
CITY_TRANSPORT_CODES: dict[str, dict[str, str]] = {
    "bengaluru": {"city": "Bengaluru", "iata": "BLR", "airport": "Kempegowda International (BLR)", "rail_code": "SBC", "rail_name": "KSR Bengaluru"},
    "bangalore": {"city": "Bengaluru", "iata": "BLR", "airport": "Kempegowda International (BLR)", "rail_code": "SBC", "rail_name": "KSR Bengaluru"},
    "mumbai": {"city": "Mumbai", "iata": "BOM", "airport": "Chhatrapati Shivaji Maharaj Intl (BOM)", "rail_code": "CSMT", "rail_name": "Mumbai CSMT"},
    "bombay": {"city": "Mumbai", "iata": "BOM", "airport": "Chhatrapati Shivaji Maharaj Intl (BOM)", "rail_code": "CSMT", "rail_name": "Mumbai CSMT"},
    "delhi": {"city": "Delhi", "iata": "DEL", "airport": "Indira Gandhi Intl (DEL)", "rail_code": "NDLS", "rail_name": "New Delhi"},
    "new delhi": {"city": "New Delhi", "iata": "DEL", "airport": "Indira Gandhi Intl (DEL)", "rail_code": "NDLS", "rail_name": "New Delhi"},
    "goa": {"city": "Goa", "iata": "GOI", "airport": "Goa Dabolim / Mopa (GOI/GOX)", "rail_code": "MAO", "rail_name": "Madgaon Jn"},
    "kerala": {"city": "Kochi (Kerala)", "iata": "COK", "airport": "Cochin International (COK)", "rail_code": "ERS", "rail_name": "Ernakulam Jn"},
    "kochi": {"city": "Kochi", "iata": "COK", "airport": "Cochin International (COK)", "rail_code": "ERS", "rail_name": "Ernakulam Jn"},
    "thiruvananthapuram": {"city": "Thiruvananthapuram", "iata": "TRV", "airport": "Trivandrum International (TRV)", "rail_code": "TVC", "rail_name": "Thiruvananthapuram Central"},
    "hyderabad": {"city": "Hyderabad", "iata": "HYD", "airport": "Rajiv Gandhi International (HYD)", "rail_code": "SC", "rail_name": "Secunderabad Jn"},
    "chennai": {"city": "Chennai", "iata": "MAA", "airport": "Chennai International (MAA)", "rail_code": "MAS", "rail_name": "MGR Chennai Central"},
    "kolkata": {"city": "Kolkata", "iata": "CCU", "airport": "Netaji Subhas Chandra Bose Intl (CCU)", "rail_code": "HWH", "rail_name": "Howrah Jn"},
    "jaipur": {"city": "Jaipur", "iata": "JAI", "airport": "Jaipur International (JAI)", "rail_code": "JP", "rail_name": "Jaipur Jn"},
    "manali": {"city": "Manali (Kullu/Chandigarh hub)", "iata": "KUU", "airport": "Kullu–Manali (KUU)", "rail_code": "CDG", "rail_name": "Chandigarh (nearest railhub)"},
    "shimla": {"city": "Shimla", "iata": "SLV", "airport": "Shimla Airport (SLV)", "rail_code": "SML", "rail_name": "Shimla"},
    "ooty": {"city": "Ooty (Coimbatore hub)", "iata": "CJB", "airport": "Coimbatore International (CJB)", "rail_code": "MTP", "rail_name": "Mettupalayam / UAM"},
    "darjeeling": {"city": "Darjeeling (Bagdogra hub)", "iata": "IXB", "airport": "Bagdogra Airport (IXB)", "rail_code": "NJP", "rail_name": "New Jalpaiguri (NJP)"},
    "kashmir": {"city": "Srinagar (Kashmir)", "iata": "SXR", "airport": "Sheikh ul-Alam Intl (SXR)", "rail_code": "JAT", "rail_name": "Jammu Tawi / Banihal"},
    "srinagar": {"city": "Srinagar", "iata": "SXR", "airport": "Sheikh ul-Alam Intl (SXR)", "rail_code": "SINA", "rail_name": "Srinagar"},
    "pune": {"city": "Pune", "iata": "PNQ", "airport": "Pune Airport (PNQ)", "rail_code": "PUNE", "rail_name": "Pune Jn"},
    "ahmedabad": {"city": "Ahmedabad", "iata": "AMD", "airport": "Sardar Vallabhbhai Patel Intl (AMD)", "rail_code": "ADI", "rail_name": "Ahmedabad Jn"},
    "bidar": {"city": "Bidar", "iata": "HYD", "airport": "Bidar / Hyderabad Intl (HYD)", "rail_code": "BIDR", "rail_name": "Bidar"},
    "dubai": {"city": "Dubai", "iata": "DXB", "airport": "Dubai International (DXB)", "rail_code": "", "rail_name": ""},
    "singapore": {"city": "Singapore", "iata": "SIN", "airport": "Singapore Changi (SIN)", "rail_code": "", "rail_name": ""},
    "bangkok": {"city": "Bangkok", "iata": "BKK", "airport": "Suvarnabhumi (BKK)", "rail_code": "", "rail_name": ""},
    "bali": {"city": "Bali (Denpasar)", "iata": "DPS", "airport": "Ngurah Rai Intl (DPS)", "rail_code": "", "rail_name": ""},
    "london": {"city": "London", "iata": "LON", "airport": "London All Airports (LON)", "rail_code": "", "rail_name": ""},
    "paris": {"city": "Paris", "iata": "PAR", "airport": "Paris All Airports (PAR)", "rail_code": "", "rail_name": ""},
    "tokyo": {"city": "Tokyo", "iata": "TYO", "airport": "Tokyo All Airports (TYO)", "rail_code": "", "rail_name": ""},
}


def _utc_checked_at_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _transport_timeout_seconds() -> int:
    try:
        raw = int(os.environ.get("TRANSPORT_REQUEST_TIMEOUT", "15"))
        return max(3, min(raw, 45))
    except ValueError:
        return 15


def _is_transport_demo_mode() -> bool:
    return str(os.environ.get("TRANSPORT_DEMO_MODE", "false")).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _check_transport_rate_limit(scope: str, max_requests: int = 25, window_seconds: int = 60) -> bool:
    client_ip = request.headers.get("X-Forwarded-For", request.remote_addr or "local").split(",")[0].strip()
    bucket_key = f"{scope}:{client_ip}"
    now = time.time()
    q = _TRANSPORT_RATE_LIMITS.setdefault(bucket_key, deque())
    while q and (now - q[0]) > window_seconds:
        q.popleft()
    if len(q) >= max_requests:
        return False
    q.append(now)
    return True


def _resolve_transport_place(place: str) -> dict[str, str]:
    cleaned = place.strip()
    key = cleaned.lower()
    if key in CITY_TRANSPORT_CODES:
        return CITY_TRANSPORT_CODES[key]
    for known_key, info in CITY_TRANSPORT_CODES.items():
        if known_key in key or key in known_key:
            return info
    if re.fullmatch(r"[A-Za-z]{3}", cleaned):
        code = cleaned.upper()
        return {"city": code, "iata": code, "airport": f"{code} Airport", "rail_code": code, "rail_name": code}
    return {
        "city": cleaned,
        "iata": "",
        "airport": cleaned,
        "rail_code": "",
        "rail_name": cleaned,
    }


def _http_request_json(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    data_bytes: bytes | None = None,
    timeout: int = 15,
) -> Any:
    merged_headers = {
        "User-Agent": OSM_USER_AGENT,
        "Accept": "application/json",
    }
    if headers:
        merged_headers.update(headers)
    req = urllib.request.Request(url, data=data_bytes, headers=merged_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}


def _format_iso_duration(iso_dur: str) -> tuple[str, int]:
    """Convert ISO-8601 duration like 'PT2H45M' to ('2h 45m', 165)."""
    if not iso_dur:
        return ("", 0)
    match = re.match(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?", str(iso_dur).strip())
    if not match:
        return (str(iso_dur), 0)
    days = int(match.group(1) or 0)
    hours = int(match.group(2) or 0) + days * 24
    mins = int(match.group(3) or 0)
    total_mins = hours * 60 + mins
    parts = []
    if hours:
        parts.append(f"{hours}h")
    if mins or not parts:
        parts.append(f"{mins}m")
    return (" ".join(parts), total_mins)


def _validate_transport_query(payload: Any) -> tuple[dict[str, Any] | None, tuple[Response, int] | None]:
    if not isinstance(payload, dict):
        return None, (jsonify({"error": "Invalid JSON payload.", "status": "validation_error"}), 400)

    origin = str(payload.get("origin") or "").strip()
    destination = str(payload.get("destination") or "").strip()
    departure_date_str = str(payload.get("departure_date") or payload.get("departureDate") or "").strip()
    return_date_str = str(payload.get("return_date") or payload.get("returnDate") or "").strip()
    trip_type = str(payload.get("trip_type") or payload.get("tripType") or "one_way").strip().lower()
    passenger_type = str(payload.get("passenger_type") or payload.get("passengerType") or "adult").strip().lower()

    if trip_type not in {"one_way", "round_trip"}:
        return None, (jsonify({"error": "trip_type must be 'one_way' or 'round_trip'.", "status": "validation_error"}), 400)
    if passenger_type not in {"adult", "student", "senior", "child"}:
        passenger_type = "adult"

    if len(origin) < 2 or len(origin) > 80:
        return None, (jsonify({"error": "Please enter a valid origin city.", "status": "validation_error"}), 400)
    if len(destination) < 2 or len(destination) > 80:
        return None, (jsonify({"error": "Please enter a valid destination city.", "status": "validation_error"}), 400)
    if origin.lower() == destination.lower():
        return None, (jsonify({"error": "Origin and destination cannot be the same.", "status": "validation_error"}), 400)

    if not departure_date_str:
        return None, (jsonify({"error": "Departure date is required (YYYY-MM-DD).", "status": "validation_error"}), 400)
    try:
        dep_date = date.fromisoformat(departure_date_str)
    except ValueError:
        return None, (jsonify({"error": "Invalid departure date format. Use YYYY-MM-DD.", "status": "validation_error"}), 400)

    today = datetime.now().date()
    if dep_date < today:
        return None, (jsonify({"error": "Departure date cannot be in the past.", "status": "validation_error"}), 400)

    ret_date = None
    if trip_type == "round_trip":
        if not return_date_str:
            return None, (jsonify({"error": "Return date is required for a round-trip search.", "status": "validation_error"}), 400)
        try:
            ret_date = date.fromisoformat(return_date_str)
        except ValueError:
            return None, (jsonify({"error": "Invalid return date format. Use YYYY-MM-DD.", "status": "validation_error"}), 400)
        if ret_date < dep_date:
            return None, (jsonify({"error": "Return date cannot be earlier than departure date.", "status": "validation_error"}), 400)
    elif return_date_str:
        try:
            ret_date = date.fromisoformat(return_date_str)
            if ret_date < dep_date:
                return None, (jsonify({"error": "Return date cannot be earlier than departure date.", "status": "validation_error"}), 400)
        except ValueError:
            return None, (jsonify({"error": "Invalid return date format. Use YYYY-MM-DD.", "status": "validation_error"}), 400)

    try:
        passengers = int(payload.get("passengers") or 1)
    except (TypeError, ValueError):
        return None, (jsonify({"error": "Passengers must be a valid integer.", "status": "validation_error"}), 400)
    if passengers < 1 or passengers > 20:
        return None, (jsonify({"error": "Number of passengers must be between 1 and 20.", "status": "validation_error"}), 400)

    return {
        "origin": origin,
        "destination": destination,
        "departure_date": departure_date_str,
        "return_date": return_date_str if trip_type == "round_trip" else "",
        "trip_type": trip_type,
        "passengers": passengers,
        "passenger_type": passenger_type,
        "origin_info": _resolve_transport_place(origin),
        "destination_info": _resolve_transport_place(destination),
    }, None


def _build_external_booking_urls(query: dict[str, Any]) -> dict[str, str]:
    origin = query["origin"]
    dest = query["destination"]
    dep = query["departure_date"]
    ret = query.get("return_date")
    flights_prompt = f"Flights from {origin} to {dest} on {dep}" + (f" return {ret}" if ret else "")
    return {
        "train": "https://www.irctc.co.in/nget/train-search",
        "bus": "https://www.redbus.in/",
        "flight": "https://www.google.com/travel/flights?q=" + urllib.parse.quote(flights_prompt),
    }


def _provider_error_response(
    mode: str,
    provider_name: str,
    booking_url: str,
    checked_at: str,
    exc: Exception,
) -> tuple[Response, int]:
    err_str = str(exc)
    is_timeout = isinstance(exc, (TimeoutError, urllib.error.URLError)) and (
        "timed out" in err_str.lower() or isinstance(exc, TimeoutError)
    )
    if isinstance(exc, urllib.error.HTTPError):
        status_code = 504 if exc.code == 504 else 502
        msg = f"{provider_name} returned HTTP {exc.code}. Please try again or continue on the official booking site."
        status_label = "provider_timeout" if exc.code == 504 else "provider_error"
    elif is_timeout or isinstance(exc, TimeoutError):
        status_code = 504
        msg = f"{provider_name} request timed out. Please retry shortly or use the official booking link."
        status_label = "provider_timeout"
    else:
        status_code = 503
        msg = f"{provider_name} is temporarily unreachable ({err_str})."
        status_label = "provider_unavailable"

    return (
        jsonify(
            {
                "mode": mode,
                "status": status_label,
                "data_type": "Search provider unavailable",
                "provider": provider_name,
                "error": msg,
                "message": msg,
                "results": [],
                "booking_url": booking_url,
                "external_booking_required": True,
                "checked_at": checked_at,
                "disclaimer": "Live inventory could not be retrieved. Seats and fares change dynamically on official portals.",
            }
        ),
        status_code,
    )


def _demo_trains_payload(query: dict[str, Any], checked_at: str, booking_url: str) -> dict[str, Any]:
    o = query["origin_info"]
    d = query["destination_info"]
    src = f"{o['rail_name']} ({o['rail_code'] or 'SRC'})"
    dst = f"{d['rail_name']} ({d['rail_code'] or 'DST'})"
    results = [
        {
            "direction": "Outbound",
            "train_name": f"{o['city']}-{d['city']} Superfast Express (DEMO)",
            "train_number": "DEMO-12901",
            "source_station": src,
            "destination_station": dst,
            "departure_time": f"{query['departure_date']} 06:15",
            "arrival_time": f"{query['departure_date']} 20:40",
            "duration": "14h 25m",
            "duration_minutes": 865,
            "travel_class": "3A",
            "availability_status": "DEMO / AVAILABLE 18",
            "available_seats": 18,
            "fare": 1480,
            "currency": "INR",
            "booking_url": booking_url,
            "is_demo": True,
        },
        {
            "direction": "Outbound",
            "train_name": f"{o['city']}-{d['city']} Mail Express (DEMO)",
            "train_number": "DEMO-16530",
            "source_station": src,
            "destination_station": dst,
            "departure_time": f"{query['departure_date']} 21:00",
            "arrival_time": f"{query['departure_date']} 13:15 (+1d)",
            "duration": "16h 15m",
            "duration_minutes": 975,
            "travel_class": "SL",
            "availability_status": "DEMO / RAC 6",
            "available_seats": 6,
            "fare": 560,
            "currency": "INR",
            "booking_url": booking_url,
            "is_demo": True,
        },
    ]
    return {
        "mode": "train",
        "status": "demo",
        "is_demo": True,
        "data_type": "DEMO DATA (Simulated — Not Live)",
        "provider": "Development Demo Mode (TRANSPORT_DEMO_MODE=true)",
        "query": {"origin": query["origin"], "destination": query["destination"], "departure_date": query["departure_date"], "return_date": query["return_date"], "trip_type": query["trip_type"], "passengers": query["passengers"]},
        "results": results,
        "booking_url": booking_url,
        "external_booking_required": True,
        "checked_at": checked_at,
        "disclaimer": "DEMO DATA ONLY: Simulated placeholder schedule for UI development. Do not rely on these times, seats, or fares. Set TRANSPORT_DEMO_MODE=false before production use.",
    }


def _demo_buses_payload(query: dict[str, Any], checked_at: str, booking_url: str) -> dict[str, Any]:
    results = [
        {
            "direction": "Outbound",
            "operator": "Demo Travels Multi-Axle",
            "bus_type": "AC Sleeper Volvo",
            "is_ac": True,
            "coach_category": "Sleeper",
            "departure_time": f"{query['departure_date']} 20:30",
            "arrival_time": f"{query['departure_date']} 07:15 (+1d)",
            "duration": "10h 45m",
            "duration_minutes": 645,
            "boarding_point": f"{query['origin']} Central Terminal",
            "dropping_point": f"{query['destination']} City Hub",
            "available_seats": 14,
            "fare": 1350,
            "currency": "INR",
            "cancellation_policy": "Demo policy: verify operator rules before booking.",
            "booking_url": booking_url,
            "is_demo": True,
        },
        {
            "direction": "Outbound",
            "operator": "Demo Express Coach",
            "bus_type": "Non-AC Seater",
            "is_ac": False,
            "coach_category": "Seater",
            "departure_time": f"{query['departure_date']} 07:00",
            "arrival_time": f"{query['departure_date']} 16:30",
            "duration": "9h 30m",
            "duration_minutes": 570,
            "boarding_point": f"{query['origin']} Main Bus Stand",
            "dropping_point": f"{query['destination']} Main Bus Stand",
            "available_seats": 22,
            "fare": 720,
            "currency": "INR",
            "cancellation_policy": "Demo policy: verify operator rules before booking.",
            "booking_url": booking_url,
            "is_demo": True,
        },
    ]
    return {
        "mode": "bus",
        "status": "demo",
        "is_demo": True,
        "data_type": "DEMO DATA (Simulated — Not Live)",
        "provider": "Development Demo Mode (TRANSPORT_DEMO_MODE=true)",
        "query": {"origin": query["origin"], "destination": query["destination"], "departure_date": query["departure_date"], "return_date": query["return_date"], "trip_type": query["trip_type"], "passengers": query["passengers"]},
        "results": results,
        "booking_url": booking_url,
        "external_booking_required": True,
        "checked_at": checked_at,
        "disclaimer": "DEMO DATA ONLY: Simulated placeholder bus inventory for UI development. Not live seat availability.",
    }


def _demo_flights_payload(query: dict[str, Any], checked_at: str, booking_url: str) -> dict[str, Any]:
    o_code = query["origin_info"]["iata"] or query["origin"][:3].upper()
    d_code = query["destination_info"]["iata"] or query["destination"][:3].upper()
    results = [
        {
            "direction": "Round-Trip" if query["trip_type"] == "round_trip" else "One-Way",
            "airline": "Demo Air India",
            "airline_code": "DM",
            "flight_number": "DM-402",
            "departure_airport": o_code,
            "arrival_airport": d_code,
            "departure_time": f"{query['departure_date']}T08:15",
            "arrival_time": f"{query['departure_date']}T10:35",
            "duration": "2h 20m",
            "duration_minutes": 140,
            "stops": 0,
            "baggage": "15 kg check-in / 7 kg cabin (DEMO)",
            "fare": 5450 if query["trip_type"] == "one_way" else 10400,
            "currency": "INR",
            "price_confirmed": False,
            "booking_url": booking_url,
            "is_demo": True,
        },
        {
            "direction": "Round-Trip" if query["trip_type"] == "round_trip" else "One-Way",
            "airline": "Demo SkyWays",
            "airline_code": "DS",
            "flight_number": "DS-718",
            "departure_airport": o_code,
            "arrival_airport": d_code,
            "departure_time": f"{query['departure_date']}T15:10",
            "arrival_time": f"{query['departure_date']}T19:05",
            "duration": "3h 55m",
            "duration_minutes": 235,
            "stops": 1,
            "baggage": "15 kg check-in (DEMO)",
            "fare": 4620 if query["trip_type"] == "one_way" else 8900,
            "currency": "INR",
            "price_confirmed": False,
            "booking_url": booking_url,
            "is_demo": True,
        },
    ]
    return {
        "mode": "flight",
        "status": "demo",
        "is_demo": True,
        "data_type": "DEMO DATA (Simulated — Not Live)",
        "provider": "Development Demo Mode (TRANSPORT_DEMO_MODE=true)",
        "query": {"origin": query["origin"], "destination": query["destination"], "departure_date": query["departure_date"], "return_date": query["return_date"], "trip_type": query["trip_type"], "passengers": query["passengers"]},
        "results": results,
        "booking_url": booking_url,
        "external_booking_required": True,
        "checked_at": checked_at,
        "disclaimer": "DEMO DATA ONLY: Simulated placeholder flights for UI development. Not live airline fares or seats.",
    }


def _get_amadeus_access_token(base_url: str, client_id: str, client_secret: str, timeout: int) -> str:
    now = time.time()
    if (
        _AMADEUS_TOKEN_CACHE.get("token")
        and _AMADEUS_TOKEN_CACHE.get("base_url") == base_url
        and now < float(_AMADEUS_TOKEN_CACHE.get("expires_at", 0.0))
    ):
        return str(_AMADEUS_TOKEN_CACHE["token"])

    token_url = f"{base_url.rstrip('/')}/v1/security/oauth2/token"
    form_bytes = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        }
    ).encode("utf-8")
    token_resp = _http_request_json(
        token_url,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data_bytes=form_bytes,
        timeout=timeout,
    )
    access_token = str(token_resp.get("access_token") or "")
    if not access_token:
        raise RuntimeError("Amadeus OAuth2 token response did not contain access_token.")
    expires_in = int(token_resp.get("expires_in") or 1799)
    _AMADEUS_TOKEN_CACHE["token"] = access_token
    _AMADEUS_TOKEN_CACHE["base_url"] = base_url
    _AMADEUS_TOKEN_CACHE["expires_at"] = now + max(60, expires_in - 30)
    return access_token


@app.route("/api/transport/trains", methods=["POST"])
def api_transport_trains():
    if not _check_transport_rate_limit("trains"):
        return jsonify({"error": "Too many train search requests. Please wait a minute and retry.", "status": "rate_limited"}), 429

    query, err_resp = _validate_transport_query(request.get_json(silent=True))
    if err_resp or not query:
        return err_resp  # type: ignore[return-value]

    checked_at = _utc_checked_at_iso()
    booking_urls = _build_external_booking_urls(query)
    train_booking_url = booking_urls["train"]

    base_url = os.environ.get("IRCTC_TIES_BASE_URL", "").strip()
    api_key = os.environ.get("IRCTC_TIES_API_KEY", "").strip()
    client_id = os.environ.get("IRCTC_TIES_CLIENT_ID", "").strip()
    client_secret = os.environ.get("IRCTC_TIES_CLIENT_SECRET", "").strip()
    has_creds = bool(base_url and (api_key or (client_id and client_secret)))

    if not has_creds:
        if _is_transport_demo_mode():
            return jsonify(_demo_trains_payload(query, checked_at, train_booking_url)), 200
        return (
            jsonify(
                {
                    "mode": "train",
                    "status": "provider_unavailable",
                    "data_type": "Search provider unavailable — External booking required",
                    "provider": "IRCTC TIES (Authorised Enquiry API)",
                    "credentials_required": True,
                    "external_booking_required": True,
                    "message": (
                        "Live Indian Railways availability is not configured. IRCTC TIES is an authorised, "
                        "enquiry-only B2B integration requiring legal entity onboarding, commercial agreement, "
                        "ABCC/RDS advance deposits, IP whitelisting, and UAT approval. Use the official IRCTC portal below."
                    ),
                    "query": {
                        "origin": query["origin"],
                        "destination": query["destination"],
                        "departure_date": query["departure_date"],
                        "return_date": query["return_date"],
                        "trip_type": query["trip_type"],
                        "passengers": query["passengers"],
                    },
                    "results": [],
                    "booking_url": train_booking_url,
                    "checked_at": checked_at,
                    "disclaimer": "Seats and fares can change before booking on the official IRCTC portal.",
                }
            ),
            200,
        )

    timeout = _transport_timeout_seconds()
    try:
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["X-API-Key"] = api_key
        if client_id and client_secret:
            headers["X-Client-Id"] = client_id
            headers["X-Client-Secret"] = client_secret

        req_payload = {
            "source": query["origin_info"]["rail_code"] or query["origin"],
            "destination": query["destination_info"]["rail_code"] or query["destination"],
            "departure_date": query["departure_date"],
            "return_date": query["return_date"],
            "trip_type": query["trip_type"],
            "passengers": query["passengers"],
            "passenger_type": query["passenger_type"],
        }
        provider_data = _http_request_json(
            base_url,
            method="POST",
            headers=headers,
            data_bytes=json.dumps(req_payload).encode("utf-8"),
            timeout=timeout,
        )
        raw_trains = provider_data.get("trains") or provider_data.get("results") or provider_data.get("data") or []
        results = []
        for item in raw_trains:
            if not isinstance(item, dict):
                continue
            results.append(
                {
                    "direction": item.get("direction") or "Outbound",
                    "train_name": item.get("train_name") or item.get("trainName") or "Train Service",
                    "train_number": item.get("train_number") or item.get("trainNumber") or "",
                    "source_station": item.get("source_station") or item.get("fromStnName") or query["origin"],
                    "destination_station": item.get("destination_station") or item.get("toStnName") or query["destination"],
                    "departure_time": item.get("departure_time") or item.get("departureTime") or "",
                    "arrival_time": item.get("arrival_time") or item.get("arrivalTime") or "",
                    "duration": item.get("duration") or "",
                    "duration_minutes": int(item.get("duration_minutes") or 0),
                    "travel_class": item.get("travel_class") or item.get("classCode") or "",
                    "availability_status": item.get("availability_status") or item.get("status") or "",
                    "available_seats": item.get("available_seats"),
                    "fare": item.get("fare"),
                    "currency": item.get("currency") or "INR",
                    "booking_url": item.get("booking_url") or train_booking_url,
                }
            )

        status = "live" if results else "no_results"
        return (
            jsonify(
                {
                    "mode": "train",
                    "status": status,
                    "data_type": "Live availability" if results else "Live provider response (0 services)",
                    "provider": "IRCTC TIES (Authorised Enquiry API)",
                    "external_booking_required": True,
                    "message": "" if results else "No services found for the selected date.",
                    "results": results,
                    "booking_url": train_booking_url,
                    "checked_at": checked_at,
                    "disclaimer": "Seats and prices are provided by the configured rail provider and can change before booking.",
                }
            ),
            200,
        )
    except Exception as exc:
        return _provider_error_response("train", "IRCTC TIES", train_booking_url, checked_at, exc)


@app.route("/api/transport/buses", methods=["POST"])
def api_transport_buses():
    if not _check_transport_rate_limit("buses"):
        return jsonify({"error": "Too many bus search requests. Please wait a minute and retry.", "status": "rate_limited"}), 429

    query, err_resp = _validate_transport_query(request.get_json(silent=True))
    if err_resp or not query:
        return err_resp  # type: ignore[return-value]

    checked_at = _utc_checked_at_iso()
    booking_urls = _build_external_booking_urls(query)
    bus_booking_url = booking_urls["bus"]

    base_url = os.environ.get("REDBUS_API_BASE_URL", "").strip()
    partner_key = os.environ.get("REDBUS_PARTNER_KEY", "").strip()
    partner_secret = os.environ.get("REDBUS_PARTNER_SECRET", "").strip()
    has_creds = bool(base_url and partner_key)

    if not has_creds:
        if _is_transport_demo_mode():
            return jsonify(_demo_buses_payload(query, checked_at, bus_booking_url)), 200
        return (
            jsonify(
                {
                    "mode": "bus",
                    "status": "provider_unavailable",
                    "data_type": "Search provider unavailable — External booking required",
                    "provider": "redBus SeatSeller / Authorised Bus Partner API",
                    "credentials_required": True,
                    "external_booking_required": True,
                    "message": (
                        "Live intercity bus inventory is not configured. redBus SeatSeller / bus aggregator APIs require "
                        "registered Indian business KYC/GST verification, commercial contract approval, and an advance "
                        "partner deposit. Use the official bus booking portal below."
                    ),
                    "query": {
                        "origin": query["origin"],
                        "destination": query["destination"],
                        "departure_date": query["departure_date"],
                        "return_date": query["return_date"],
                        "trip_type": query["trip_type"],
                        "passengers": query["passengers"],
                    },
                    "results": [],
                    "booking_url": bus_booking_url,
                    "checked_at": checked_at,
                    "disclaimer": "Seats and ticket fares vary in real time on booking portals.",
                }
            ),
            200,
        )

    timeout = _transport_timeout_seconds()
    try:
        headers = {
            "Content-Type": "application/json",
            "X-Partner-Key": partner_key,
        }
        if partner_secret:
            headers["X-Partner-Secret"] = partner_secret

        req_payload = {
            "origin": query["origin"],
            "destination": query["destination"],
            "departure_date": query["departure_date"],
            "return_date": query["return_date"],
            "trip_type": query["trip_type"],
            "passengers": query["passengers"],
        }
        provider_data = _http_request_json(
            base_url,
            method="POST",
            headers=headers,
            data_bytes=json.dumps(req_payload).encode("utf-8"),
            timeout=timeout,
        )
        raw_buses = provider_data.get("availableTrips") or provider_data.get("buses") or provider_data.get("results") or []
        results = []
        for item in raw_buses:
            if not isinstance(item, dict):
                continue
            bus_type = str(item.get("bus_type") or item.get("busType") or "Bus")
            is_ac = item.get("is_ac")
            if is_ac is None:
                lower_bt = bus_type.lower()
                is_ac = ("non-ac" not in lower_bt and "non ac" not in lower_bt) and ("ac" in lower_bt or "volvo" in lower_bt)
            coach_category = item.get("coach_category")
            if not coach_category:
                lower_bt = bus_type.lower()
                coach_category = "Sleeper" if "sleeper" in lower_bt else ("Seater" if "seater" in lower_bt else "Standard")
            results.append(
                {
                    "direction": item.get("direction") or "Outbound",
                    "operator": item.get("operator") or item.get("travels") or "Bus Operator",
                    "bus_type": bus_type,
                    "is_ac": bool(is_ac),
                    "coach_category": coach_category,
                    "departure_time": item.get("departure_time") or item.get("departureTime") or "",
                    "arrival_time": item.get("arrival_time") or item.get("arrivalTime") or "",
                    "duration": item.get("duration") or "",
                    "duration_minutes": int(item.get("duration_minutes") or 0),
                    "boarding_point": item.get("boarding_point") or query["origin"],
                    "dropping_point": item.get("dropping_point") or query["destination"],
                    "available_seats": item.get("available_seats") or item.get("availableSeats"),
                    "fare": item.get("fare") or item.get("fares"),
                    "currency": item.get("currency") or "INR",
                    "cancellation_policy": item.get("cancellation_policy") or item.get("cancellationPolicy") or "",
                    "booking_url": item.get("booking_url") or bus_booking_url,
                }
            )

        status = "live" if results else "no_results"
        return (
            jsonify(
                {
                    "mode": "bus",
                    "status": status,
                    "data_type": "Live availability" if results else "Live provider response (0 services)",
                    "provider": "Authorised Bus Partner API",
                    "external_booking_required": True,
                    "message": "" if results else "No services found for the selected date.",
                    "results": results,
                    "booking_url": bus_booking_url,
                    "checked_at": checked_at,
                    "disclaimer": "Seat availability and fares are returned by the bus partner API and may change at checkout.",
                }
            ),
            200,
        )
    except Exception as exc:
        return _provider_error_response("bus", "Bus Partner API", bus_booking_url, checked_at, exc)


def _parse_amadeus_offers(
    offers: list[dict[str, Any]],
    dictionaries: dict[str, Any],
    price_confirmed: bool,
    booking_url: str,
    trip_type: str,
) -> list[dict[str, Any]]:
    carriers = dictionaries.get("carriers") if isinstance(dictionaries, dict) else {}
    if not isinstance(carriers, dict):
        carriers = {}

    parsed = []
    for offer in offers:
        if not isinstance(offer, dict):
            continue
        itineraries = offer.get("itineraries") or []
        if not itineraries:
            continue
        first_itin = itineraries[0]
        segments = first_itin.get("segments") or []
        if not segments:
            continue

        first_seg = segments[0]
        last_seg = segments[-1]
        carrier_code = str(first_seg.get("carrierCode") or (offer.get("validatingAirlineCodes") or [""])[0] or "")
        flight_num = str(first_seg.get("number") or "")
        airline_name = str(carriers.get(carrier_code) or carrier_code or "Airline")
        dep_info = first_seg.get("departure") or {}
        arr_info = last_seg.get("arrival") or {}
        dur_text, dur_mins = _format_iso_duration(str(first_itin.get("duration") or ""))
        stops = max(0, len(segments) - 1)

        baggage_text = ""
        traveler_pricings = offer.get("travelerPricings") or []
        if traveler_pricings and isinstance(traveler_pricings[0], dict):
            fare_details = traveler_pricings[0].get("fareDetailsBySegment") or []
            if fare_details and isinstance(fare_details[0], dict):
                bags = fare_details[0].get("includedCheckedBags") or {}
                if isinstance(bags, dict):
                    if bags.get("weight") and bags.get("weightUnit"):
                        baggage_text = f"{bags['weight']} {bags['weightUnit']} check-in"
                    elif bags.get("quantity") is not None:
                        baggage_text = f"{bags['quantity']} checked bag(s)"

        price_obj = offer.get("price") or {}
        grand_total = price_obj.get("grandTotal") or price_obj.get("total")
        try:
            fare_val: float | None = round(float(grand_total), 2) if grand_total is not None else None
        except (TypeError, ValueError):
            fare_val = None

        return_summary = ""
        if trip_type == "round_trip" and len(itineraries) > 1:
            ret_segs = itineraries[1].get("segments") or []
            if ret_segs:
                ret_dep = (ret_segs[0].get("departure") or {}).get("at", "")
                ret_arr = (ret_segs[-1].get("arrival") or {}).get("at", "")
                return_summary = f"{ret_dep} → {ret_arr}"

        parsed.append(
            {
                "direction": "Round-Trip" if trip_type == "round_trip" else "One-Way",
                "airline": airline_name,
                "airline_code": carrier_code,
                "flight_number": f"{carrier_code}-{flight_num}" if carrier_code and flight_num else flight_num,
                "departure_airport": dep_info.get("iataCode") or "",
                "arrival_airport": arr_info.get("iataCode") or "",
                "departure_time": dep_info.get("at") or "",
                "arrival_time": arr_info.get("at") or "",
                "return_leg": return_summary,
                "duration": dur_text,
                "duration_minutes": dur_mins,
                "stops": stops,
                "baggage": baggage_text,
                "fare": fare_val,
                "currency": price_obj.get("currency") or "INR",
                "price_confirmed": price_confirmed,
                "booking_url": booking_url,
            }
        )
    return parsed


@app.route("/api/transport/flights", methods=["POST"])
def api_transport_flights():
    if not _check_transport_rate_limit("flights"):
        return jsonify({"error": "Too many flight search requests. Please wait a minute and retry.", "status": "rate_limited"}), 429

    query, err_resp = _validate_transport_query(request.get_json(silent=True))
    if err_resp or not query:
        return err_resp  # type: ignore[return-value]

    checked_at = _utc_checked_at_iso()
    booking_urls = _build_external_booking_urls(query)
    flight_booking_url = booking_urls["flight"]

    base_url = os.environ.get("AMADEUS_BASE_URL", "https://test.api.amadeus.com").strip() or "https://test.api.amadeus.com"
    client_id = os.environ.get("AMADEUS_CLIENT_ID", "").strip()
    client_secret = os.environ.get("AMADEUS_CLIENT_SECRET", "").strip()
    has_creds = bool(client_id and client_secret)

    if not has_creds:
        if _is_transport_demo_mode():
            return jsonify(_demo_flights_payload(query, checked_at, flight_booking_url)), 200
        return (
            jsonify(
                {
                    "mode": "flight",
                    "status": "provider_unavailable",
                    "data_type": "Search provider unavailable — External booking required",
                    "provider": "Amadeus Enterprise Flight APIs",
                    "credentials_required": True,
                    "external_booking_required": True,
                    "message": (
                        "Live flight availability is not configured. Note: Amadeus permanently shut down its free Self-Service "
                        "API portal; new flight integrations require an Amadeus Enterprise commercial agreement (or an authorised "
                        "consolidator), OAuth 2.0 credentials, and offer-pricing confirmation. Use the external flight search link below."
                    ),
                    "query": {
                        "origin": query["origin"],
                        "destination": query["destination"],
                        "origin_iata": query["origin_info"]["iata"],
                        "destination_iata": query["destination_info"]["iata"],
                        "departure_date": query["departure_date"],
                        "return_date": query["return_date"],
                        "trip_type": query["trip_type"],
                        "passengers": query["passengers"],
                    },
                    "results": [],
                    "booking_url": flight_booking_url,
                    "checked_at": checked_at,
                    "disclaimer": "Airfares and seat inventory change continuously until ticket issuance.",
                }
            ),
            200,
        )

    origin_iata = query["origin_info"]["iata"]
    dest_iata = query["destination_info"]["iata"]
    if not origin_iata or not dest_iata:
        return (
            jsonify(
                {
                    "mode": "flight",
                    "status": "provider_unavailable",
                    "data_type": "External booking required",
                    "provider": "Amadeus Enterprise Flight APIs",
                    "external_booking_required": True,
                    "message": (
                        f"Could not map '{query['origin']}' or '{query['destination']}' to a 3-letter airport IATA code "
                        "(e.g. BLR, BOM, DEL, GOI, COK). Enter 3-letter IATA airport codes or use the external flight search link."
                    ),
                    "results": [],
                    "booking_url": flight_booking_url,
                    "checked_at": checked_at,
                    "disclaimer": "Verify airport codes before booking.",
                }
            ),
            200,
        )

    timeout = _transport_timeout_seconds()
    try:
        token = _get_amadeus_access_token(base_url, client_id, client_secret, timeout)
        params: dict[str, Any] = {
            "originLocationCode": origin_iata,
            "destinationLocationCode": dest_iata,
            "departureDate": query["departure_date"],
            "adults": query["passengers"],
            "currencyCode": "INR",
            "max": 12,
        }
        if query["trip_type"] == "round_trip" and query["return_date"]:
            params["returnDate"] = query["return_date"]

        search_url = f"{base_url.rstrip('/')}/v2/shopping/flight-offers?{urllib.parse.urlencode(params)}"
        search_resp = _http_request_json(
            search_url,
            method="GET",
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout,
        )
        raw_offers = search_resp.get("data") or []
        dictionaries = search_resp.get("dictionaries") or {}

        if not raw_offers:
            return (
                jsonify(
                    {
                        "mode": "flight",
                        "status": "no_results",
                        "data_type": "Live provider response (0 offers)",
                        "provider": "Amadeus Enterprise Flight APIs",
                        "external_booking_required": True,
                        "message": "No services found for the selected date.",
                        "results": [],
                        "booking_url": flight_booking_url,
                        "checked_at": checked_at,
                        "disclaimer": "No matching flights returned by Amadeus for this route/date.",
                    }
                ),
                200,
            )

        # Confirm pricing for up to top 5 offers via Flight Offers Price endpoint
        price_confirmed = False
        confirmed_offers = raw_offers
        try:
            pricing_url = f"{base_url.rstrip('/')}/v1/shopping/flight-offers/pricing"
            pricing_body = {
                "data": {
                    "type": "flight-offers-pricing",
                    "flightOffers": raw_offers[:5],
                }
            }
            pricing_resp = _http_request_json(
                pricing_url,
                method="POST",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                data_bytes=json.dumps(pricing_body).encode("utf-8"),
                timeout=timeout,
            )
            priced_data = (pricing_resp.get("data") or {}).get("flightOffers") or []
            if priced_data:
                confirmed_offers = priced_data + raw_offers[5:]
                price_confirmed = True
        except Exception:
            # Keep initial search offers cleanly labeled as indicative if pricing confirmation fails
            price_confirmed = False

        results = _parse_amadeus_offers(
            confirmed_offers,
            dictionaries,
            price_confirmed=price_confirmed,
            booking_url=flight_booking_url,
            trip_type=query["trip_type"],
        )
        return (
            jsonify(
                {
                    "mode": "flight",
                    "status": "live" if price_confirmed else "indicative",
                    "data_type": "Live availability (Price Confirmed)" if price_confirmed else "Indicative price (Unconfirmed)",
                    "provider": "Amadeus Enterprise Flight APIs",
                    "external_booking_required": True,
                    "message": "",
                    "results": results,
                    "booking_url": flight_booking_url,
                    "checked_at": checked_at,
                    "disclaimer": "Airfares and seat availability are subject to change until final ticket issuance.",
                }
            ),
            200,
        )
    except Exception as exc:
        return _provider_error_response("flight", "Amadeus Flight API", flight_booking_url, checked_at, exc)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)

