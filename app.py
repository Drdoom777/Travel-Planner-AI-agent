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

import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from flask import Flask, jsonify, request, send_from_directory

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__, static_folder=None)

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

    def generate_reply(
        self,
        message: str,
        context: dict[str, Any] | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        # Future AI Model Hook:
        # if os.getenv("GEMINI_API_KEY"):
        #     return self._call_llm_provider(message, context, history)
        return self._rule_based_reply(message, context or {}, history or [])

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
        is_intl = (
            (dest_obj and dest_obj["scope"] == "international")
            or any(h in dest_name.lower() for h in INTERNATIONAL_HINTS)
        )
        base_daily = dest_obj["daily_cost_inr"] if dest_obj else (9500 if is_intl else 2600)

        # Pick budget tier relative to user's budget if provided
        if user_budget:
            budget_per_person_day = user_budget / max(1, travelers * days)
            if budget_per_person_day < base_daily * 0.85:
                tier_scale = 0.65  # Backpacker / budget-smart mode
            elif budget_per_person_day > base_daily * 1.45:
                tier_scale = 1.25  # Comfort / upscale mode
            else:
                tier_scale = 0.95
        else:
            tier_scale = 0.95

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
            "is_tight": bool(user_budget and user_budget < total_est),
            "is_unrealistic": bool(user_budget and user_budget < min_practical * 0.75),
        }

    def _build_itinerary_text(
        self,
        dest_name: str,
        days: int,
        budget: int | None,
        travelers: int,
        origin: str | None,
        dest_obj: dict[str, Any] | None,
    ) -> str:
        costs = self._estimate_itinerary_costs(
            dest_obj=dest_obj,
            dest_name=dest_name,
            days=days,
            travelers=travelers,
            user_budget=budget,
            has_origin=bool(origin),
        )

        attractions = (
            dest_obj["attractions"]
            if dest_obj
            else [
                f"Historic / central landmarks of {dest_name}",
                f"Popular cultural & scenic district in {dest_name}",
                f"Top local viewpoint or park in {dest_name}",
                f"Famous local bazaar & food street in {dest_name}",
                f"Day excursion / nature spot near {dest_name}",
            ]
        )
        foods = (
            dest_obj["local_food"]
            if dest_obj
            else [f"Signature regional thali or platter in {dest_name}", "Popular local street snacks", "Traditional regional sweets & tea/coffee"]
        )
        transport_tip = (
            dest_obj["transport_tips"]
            if dest_obj
            else f"Use trains or intercity buses to reach {dest_name} affordably, and local metro/buses or shared autos for sightseeing."
        )

        route_label = f"{origin} → {dest_name}" if origin else dest_name
        budget_label = f"₹{budget:,}" if budget else f"~₹{costs['total']:,} (suggested)"
        lines = [
            f"Here is your customized **{days}-Day Itinerary for {route_label}** ({travelers} traveler{'s' if travelers > 1 else ''} | Target Budget: {budget_label}):",
            "",
            "**📅 Day-by-Day Plan:**",
        ]

        # Build distinct daily activities using destination-specific attractions & foods
        shown_days = min(days, 10)
        for day in range(1, shown_days + 1):
            spot_primary = attractions[(day - 1) % len(attractions)]
            spot_secondary = attractions[day % len(attractions)]
            dish = foods[(day - 1) % len(foods)]

            if day == 1:
                lines.append(
                    f"• **Day {day} (Arrival & First Impressions):** Arrive in {dest_name}, check in to your stay, "
                    f"take an evening stroll around {spot_primary}, and try {dish}."
                )
            elif day == days:
                lines.append(
                    f"• **Day {day} (Relaxed Morning & Departure):** Enjoy breakfast with {dish}, "
                    f"pick up local souvenirs near {spot_primary}, and depart for home."
                )
            else:
                lines.append(
                    f"• **Day {day}:** Morning visit to {spot_primary}; afternoon local lunch ({dish}); "
                    f"evening sightseeing & sunset around {spot_secondary}."
                )

        if days > 10:
            lines.append(
                f"• **Days 11–{days}:** Slower-paced regional day trips, hidden cafés, and revisit your favorite neighborhoods."
            )

        lines.extend([
            "",
            f"**📍 Popular Attractions:** {', '.join(attractions[:5])}",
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

        if budget and costs["is_unrealistic"]:
            lines.append(
                f"⚠️ **Budget Note:** Your budget of ₹{budget:,} is quite tight for a {days}-day trip to {dest_name} "
                f"(a realistic bare-minimum estimate is ~₹{costs['min_practical']:,}). Consider shortening to {max(2, days - 2)} days or using sleeper trains and hostels."
            )
        elif budget and costs["is_tight"]:
            lines.append(
                f"💡 **Budget Note:** Estimated expenses (~₹{costs['total']:,}) are slightly above ₹{budget:,}. "
                f"Using budget homestays/hostels and public buses can bring costs closer to ₹{budget:,}."
            )
        elif budget:
            remaining = budget - costs["total"]
            lines.append(f"✅ **Budget Fit:** Fits comfortably within ₹{budget:,} with ~₹{remaining:,} buffer for shopping or upgrades.")

        lines.extend([
            "",
            "**💡 Budget-Saving Tips:**",
            "• Book sleeper/3AC trains or early buses 3–5 weeks in advance.",
            "• Stay slightly away from prime tourist strips and use local metro/buses.",
            "• Eat at popular local eateries for lunch and bundle nearby sights on the same day.",
        ])
        if dest_obj:
            lines.append(f"• **Best Time to Visit:** {dest_obj['best_time']}.")
        lines.append("")
        lines.append("**Disclaimer:** All prices above are approximate planning estimates in INR, not live booking prices.")
        return "\n".join(lines)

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

            return {
                "reply": self._build_itinerary_text(
                    dest_name=dest_name,
                    days=days,
                    budget=budget,
                    travelers=travelers,
                    origin=origin,
                    dest_obj=dest_obj,
                ),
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


@app.route("/api/health")
def api_health():
    return jsonify({"status": "ok", "app": "WanderWise", "assistant_engine": assistant_engine.ENGINE_NAME})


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
    "https://overpass.kumi.systems/api/interpreter",
]

CATEGORY_OVERPASS_FILTERS: dict[str, list[str]] = {
    "restaurant": ['node["amenity"="restaurant"]', 'way["amenity"="restaurant"]'],
    "cafe": ['node["amenity"="cafe"]', 'way["amenity"="cafe"]'],
    "attraction": ['node["tourism"="attraction"]', 'way["tourism"="attraction"]', 'node["historic"]', 'way["historic"]'],
    "hotel": ['node["tourism"~"hotel|guest_house|hostel|resort"]', 'way["tourism"~"hotel|guest_house|hostel|resort"]'],
    "museum": ['node["tourism"="museum"]', 'way["tourism"="museum"]'],
    "shopping": ['node["shop"~"mall|department_store|supermarket|gift"]', 'way["shop"~"mall|department_store"]'],
    "park": ['node["leisure"="park"]', 'way["leisure"="park"]'],
}


def _classify_osm_element(tags: dict[str, str]) -> str:
    if tags.get("amenity") == "restaurant":
        return "Restaurant"
    if tags.get("amenity") == "cafe":
        return "Cafe"
    if tags.get("tourism") == "museum":
        return "Museum"
    if tags.get("tourism") in ("hotel", "guest_house", "hostel", "resort"):
        return "Hotel"
    if tags.get("leisure") == "park":
        return "Park"
    if tags.get("shop"):
        return "Shopping"
    if tags.get("tourism") == "attraction" or tags.get("historic"):
        return "Tourist Attraction"
    return "Place"


def _format_osm_address(tags: dict[str, str]) -> str:
    parts = [
        tags.get("addr:housenumber"),
        tags.get("addr:street"),
        tags.get("addr:suburb"),
        tags.get("addr:city"),
    ]
    joined = ", ".join(p for p in parts if p)
    return joined


@app.route("/api/nearby")
def api_nearby_places():
    destination = (request.args.get("destination") or "").strip()
    category = (request.args.get("category") or "all").strip().lower()
    search_query = (request.args.get("query") or "").strip().lower()

    if not destination:
        return jsonify({"error": "Please enter a destination to explore nearby places."}), 400

    valid_categories = set(CATEGORY_OVERPASS_FILTERS.keys()) | {"all"}
    if category not in valid_categories:
        return jsonify({"error": f"Unsupported category '{category}'."}), 400

    try:
        center = geocode_place(destination)
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception as exc:
        return jsonify({"error": f"Unable to locate destination right now: {exc}"}), 503

    cache_key = f"{destination.lower()}::{category}"
    now = time.time()
    cached = _OVERPASS_CACHE.get(cache_key)

    if cached and (now - cached[0]) < OVERPASS_TTL_SECONDS:
        places = cached[1]
    else:
        lat, lon = center["lat"], center["lon"]
        radius = 4500

        if category == "all":
            filters = [
                'node["amenity"~"restaurant|cafe"]',
                'node["tourism"~"attraction|hotel|museum"]',
                'node["leisure"="park"]',
                'node["shop"~"mall|department_store"]',
                'way["tourism"~"attraction|museum|hotel"]',
                'way["leisure"="park"]',
            ]
        else:
            filters = CATEGORY_OVERPASS_FILTERS[category]

        union_body = ";\n  ".join(f"{flt}(around:{radius},{lat},{lon})" for flt in filters) + ";"
        overpass_ql = (
            "[out:json][timeout:18];\n"
            "(\n  " + union_body + "\n);\n"
            "out center 45;"
        )

        osm_json = None
        last_error: Exception | None = None
        for endpoint in OVERPASS_ENDPOINTS:
            try:
                osm_json = _http_post_json(endpoint, {"data": overpass_ql}, timeout=20)
                break
            except Exception as exc:
                last_error = exc

        if osm_json is None:
            return jsonify({
                "error": (
                    "OpenStreetMap Overpass service is temporarily busy or unreachable. "
                    "Please wait a few seconds and try again."
                ),
                "details": str(last_error) if last_error else "",
            }), 503

        raw_elements = osm_json.get("elements") or []
        seen_names: set[str] = set()
        places = []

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

            place_category = _classify_osm_element(tags)
            address = _format_osm_address(tags)
            cuisine = tags.get("cuisine", "").replace(";", ", ")
            website = tags.get("website") or tags.get("contact:website") or ""

            places.append({
                "name": name,
                "category": place_category,
                "lat": float(elem_lat),
                "lon": float(elem_lon),
                "distance_km": haversine_km(lat, lon, float(elem_lat), float(elem_lon)),
                "address": address,
                "cuisine": cuisine,
                "website": website,
                "google_maps_url": f"https://www.google.com/maps/dir/?api=1&destination={elem_lat},{elem_lon}",
            })

        places.sort(key=lambda p: p["distance_km"])
        places = places[:35]
        _OVERPASS_CACHE[cache_key] = (now, places)

    filtered_places = places
    if search_query:
        filtered_places = [
            p for p in places
            if search_query in p["name"].lower()
            or search_query in p["category"].lower()
            or search_query in p["address"].lower()
            or search_query in p["cuisine"].lower()
        ]

    return jsonify({
        "destination": destination,
        "center": center,
        "category": category,
        "places": filtered_places,
        "count": len(filtered_places),
        "attribution": "Place data © OpenStreetMap contributors via Overpass API. Only verified map tags are shown.",
    })


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)

