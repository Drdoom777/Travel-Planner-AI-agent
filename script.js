// =====================================================
// WANDERWISE — FRONTEND APPLICATION LOGIC
// =====================================================

window.currentTrip = null;
window.wanderWiseMap = null;
window.wanderWiseRouteBounds = null;
window.nearbyMap = null;
window.nearbyMapBounds = null;

// =====================================================
// SHARED UTILITIES
// =====================================================

function safeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);
}

function formatAssistantMarkdown(text) {
    return safeHTML(text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
}

function showToast(message) {
    const toast = document.getElementById("toastNotification");
    if (!toast) return;
    toast.textContent = message;
    toast.classList.remove("hidden");
    clearTimeout(window._toastTimer);
    window._toastTimer = setTimeout(() => {
        toast.classList.add("hidden");
    }, 3200);
}

function loaderHTML(message) {
    return `
        <div class="loader-box">
            <div class="spinner" aria-hidden="true"></div>
            <span>${safeHTML(message)}</span>
        </div>
    `;
}

async function apiRequest(url, options = {}) {
    let response;
    try {
        response = await fetch(url, {
            headers: {
                "Content-Type": "application/json",
                ...(options.headers || {})
            },
            ...options
        });
    } catch (_) {
        throw new Error(
            "Cannot connect to the Flask server. Start it with 'python app.py' and open http://127.0.0.1:5000."
        );
    }

    let data = {};
    try {
        data = await response.json();
    } catch (_) {
        data = {};
    }

    if (!response.ok) {
        if (response.status === 405 && !data.error) {
            throw new Error(
                "Request failed (HTTP 405 - Method Not Allowed). Make sure Flask is running ('python app.py') and open http://127.0.0.1:5000 instead of Live Server."
            );
        }
        throw new Error(data.error || `Request failed (HTTP ${response.status}).`);
    }
    return data;
}

async function geocodePlace(place) {
    // Prefer Flask cached geocoder when served by app.py; fallback to Nominatim directly.
    try {
        const res = await fetch(`/api/geocode?q=${encodeURIComponent(place)}`);
        if (res.ok) {
            return await res.json();
        }
        if (res.status === 404) {
            const err = await res.json();
            throw new Error(err.error || `Location not found: ${place}`);
        }
    } catch (err) {
        if (err.message && err.message.startsWith("Location not found")) {
            throw err;
        }
    }

    const nominatimUrl =
        "https://nominatim.openstreetmap.org/search?format=json&limit=1&q=" +
        encodeURIComponent(place);
    const response = await fetch(nominatimUrl);
    if (!response.ok) {
        throw new Error("Location search failed.");
    }
    const data = await response.json();
    if (!data.length) {
        throw new Error("Location not found: " + place);
    }
    return {
        lat: Number(data[0].lat),
        lon: Number(data[0].lon),
        display_name: data[0].display_name || place
    };
}

function prefillDestinationAcrossTools(destination, origin = "", budget = "", days = "") {
    if (destination) {
        const destIds = ["destination", "budgetDestination", "packingDestination", "nearbyDestination", "quickWeatherInput"];
        destIds.forEach(id => {
            const el = document.getElementById(id);
            if (el) el.value = destination;
        });
    }
    if (origin) {
        ["origin", "budgetOrigin"].forEach(id => {
            const el = document.getElementById(id);
            if (el) el.value = origin;
        });
    }
    if (budget) {
        ["plannerBudget", "budgetAmount"].forEach(id => {
            const el = document.getElementById(id);
            if (el) el.value = budget;
        });
    }
    if (days) {
        ["days", "budgetDays", "packingDays"].forEach(id => {
            const el = document.getElementById(id);
            if (el) el.value = days;
        });
    }
}

// =====================================================
// PAGE NAVIGATION & MOBILE MENU
// =====================================================

function showPage(pageId) {
    document.querySelectorAll(".page").forEach(page => {
        page.classList.remove("active");
    });

    const selectedPage = document.getElementById(pageId);
    if (selectedPage) {
        selectedPage.classList.add("active");
    }

    const navTarget = pageId === "trip" ? "planner" : pageId;
    document.querySelectorAll(".nav-links a[data-page]").forEach(link => {
        link.classList.toggle("active-nav", link.dataset.page === navTarget);
    });

    const navLinks = document.getElementById("navLinks");
    const navToggle = document.getElementById("navToggle");
    if (navLinks && navLinks.classList.contains("open")) {
        navLinks.classList.remove("open");
        if (navToggle) navToggle.setAttribute("aria-expanded", "false");
    }

    window.scrollTo({ top: 0, behavior: "smooth" });

    if (pageId === "route" && window.wanderWiseMap) {
        setTimeout(() => {
            window.wanderWiseMap.invalidateSize();
            if (window.wanderWiseRouteBounds) {
                window.wanderWiseMap.fitBounds(window.wanderWiseRouteBounds, { padding: [30, 30] });
            }
        }, 220);
    }

    if (pageId === "nearby" && window.nearbyMap) {
        setTimeout(() => {
            window.nearbyMap.invalidateSize();
            if (window.nearbyMapBounds) {
                window.nearbyMap.fitBounds(window.nearbyMapBounds, { padding: [30, 30] });
            }
        }, 220);
    }
}

document.querySelectorAll("[data-page]").forEach(link => {
    link.addEventListener("click", function (event) {
        event.preventDefault();
        showPage(this.dataset.page);
    });
});

const navToggleBtn = document.getElementById("navToggle");
if (navToggleBtn) {
    navToggleBtn.addEventListener("click", () => {
        const navLinks = document.getElementById("navLinks");
        const isOpen = navLinks.classList.toggle("open");
        navToggleBtn.setAttribute("aria-expanded", String(isOpen));
    });
}

// =====================================================
// WEATHER MODULE (OPEN-METEO)
// =====================================================

function getWeatherDescription(code) {
    if (code === 0) return "☀️ Clear Sky";
    if ([1, 2].includes(code)) return "🌤 Partly Cloudy";
    if (code === 3) return "☁️ Overcast";
    if ([45, 48].includes(code)) return "🌫 Foggy";
    if ([51, 53, 55].includes(code)) return "🌦 Drizzle";
    if ([61, 63, 65, 80, 81, 82].includes(code)) return "🌧 Rainy";
    if ([71, 73, 75, 77, 85, 86].includes(code)) return "❄️ Snow";
    if ([95, 96, 99].includes(code)) return "⛈ Thunderstorm";
    return "🌤 Weather Info";
}

async function fetchAndRenderWeather(placeName, coords = null) {
    const weatherResults = document.getElementById("weatherResults");
    if (!weatherResults) return;
    weatherResults.innerHTML = loaderHTML(`Fetching weather for ${placeName}...`);

    try {
        const end = coords || await geocodePlace(placeName);
        const weatherURL =
            `https://api.open-meteo.com/v1/forecast?latitude=${end.lat}&longitude=${end.lon}` +
            "&current=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m" +
            "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code" +
            "&forecast_days=7&timezone=auto";

        const weatherResponse = await fetch(weatherURL);
        if (!weatherResponse.ok) {
            throw new Error("Weather unavailable");
        }

        const weatherData = await weatherResponse.json();
        const current = weatherData.current;
        const daily = weatherData.daily;

        let forecastHTML = "";
        for (let i = 0; i < daily.time.length; i++) {
            forecastHTML += `
                <div class="feature-card">
                    <h3>${safeHTML(daily.time[i])}</h3>
                    <p>${getWeatherDescription(daily.weather_code[i])}</p>
                    <p>Max: ${daily.temperature_2m_max[i]}°C</p>
                    <p>Min: ${daily.temperature_2m_min[i]}°C</p>
                    <p>Rain chance: ${daily.precipitation_probability_max[i] ?? "N/A"}%</p>
                </div>
            `;
        }

        weatherResults.innerHTML = `
            <div class="weather-card">
                <h2>🌤 Weather in ${safeHTML(placeName)}</h2>
                <h1>${current.temperature_2m}°C</h1>
                <h3>${getWeatherDescription(current.weather_code)}</h3>
                <p>Feels like: ${current.apparent_temperature}°C | Humidity: ${current.relative_humidity_2m}%</p>
                <p>Wind: ${current.wind_speed_10m} km/h | Precipitation: ${current.precipitation} mm</p>
                <h3>📅 7-Day Forecast</h3>
                <div class="feature-grid">${forecastHTML}</div>
                <small>Weather data: Open-Meteo</small>
            </div>
        `;
    } catch (err) {
        weatherResults.innerHTML = `<p class="empty-state">Unable to load weather for "${safeHTML(placeName)}". ${safeHTML(err.message)}</p>`;
    }
}

const quickWeatherForm = document.getElementById("quickWeatherForm");
if (quickWeatherForm) {
    quickWeatherForm.addEventListener("submit", async event => {
        event.preventDefault();
        const city = document.getElementById("quickWeatherInput").value.trim();
        if (!city) return;
        await fetchAndRenderWeather(city);
    });
}

// =====================================================
// TRIP PLANNER & ROUTE / BOOKING (EXISTING + UPGRADED)
// =====================================================

const travelForm = document.getElementById("travelForm");

if (travelForm) {
    travelForm.addEventListener("submit", async function (event) {
        event.preventDefault();

        const origin = document.getElementById("origin").value.trim();
        const destination = document.getElementById("destination").value.trim();
        const budget = Number(document.getElementById("plannerBudget").value);
        const days = Number(document.getElementById("days").value);

        if (!origin || !destination || budget <= 0 || days < 1 || days > 30) {
            showToast("Please enter valid travel details (1–30 days, positive budget).");
            return;
        }

        const tripResults = document.getElementById("tripResults");
        const routeResults = document.getElementById("routeResults");
        const bookingResults = document.getElementById("bookingResults");

        showPage("trip");
        tripResults.innerHTML = loaderHTML(`Planning your ${days}-day adventure from ${origin} to ${destination}...`);
        routeResults.innerHTML = loaderHTML("Calculating your driving route...");
        bookingResults.innerHTML = loaderHTML("Preparing your booking links...");

        try {
            const start = await geocodePlace(origin);
            const end = await geocodePlace(destination);

            // Sync destination across other tools
            prefillDestinationAcrossTools(destination, origin, budget, days);

            // Fetch weather in background
            fetchAndRenderWeather(destination, end);

            // Driving route via OSRM (graceful fallback if ocean separates origin & destination)
            let distanceText = "Not drivable (flight/sea route)";
            let durationText = "See flight options";
            let routeGeometryCoords = null;

            try {
                const routeURL =
                    `https://router.project-osrm.org/route/v1/driving/` +
                    `${start.lon},${start.lat};${end.lon},${end.lat}` +
                    "?overview=full&geometries=geojson";
                const routeResponse = await fetch(routeURL);
                if (routeResponse.ok) {
                    const routeData = await routeResponse.json();
                    if (routeData.code === "Ok" && routeData.routes.length) {
                        const route = routeData.routes[0];
                        distanceText = `${(route.distance / 1000).toFixed(1)} km`;
                        durationText = `${(route.duration / 3600).toFixed(1)} hours`;
                        routeGeometryCoords = route.geometry.coordinates.map(pt => [pt[1], pt[0]]);
                    }
                }
            } catch (_) {
                // Keep non-drivable fallback
            }

            // Build itinerary
            const dailyBudget = Math.round(budget / days);
            const itineraryItems = [];
            let itineraryHTML = "";

            for (let i = 1; i <= days; i++) {
                const summary =
                    i === 1
                        ? `Arrival from ${origin}, check-in & sunset walk.`
                        : i === days
                        ? "Local café breakfast, souvenir shopping & departure."
                        : "Morning local attractions, afternoon food tasting & evening markets.";
                itineraryItems.push({ day: i, summary, dailyBudget });
                itineraryHTML += `
                    <div class="feature-card">
                        <h3>📅 Day ${i}</h3>
                        <p>🌅 Morning: ${i === 1 ? `Arrive in ${safeHTML(destination)} & settle in` : "Explore top local attractions"}.</p>
                        <p>🍽 Afternoon: Enjoy regional food & sightseeing.</p>
                        <p>🌆 Evening: ${i === days ? "Wrap up & prepare for return" : "Discover local markets & viewpoints"}.</p>
                        <p>💰 Daily budget: ₹${dailyBudget.toLocaleString("en-IN")}</p>
                    </div>
                `;
            }

            window.currentTrip = {
                origin,
                destination,
                budget,
                days,
                dailyBudget,
                distance: distanceText,
                duration: durationText,
                itineraryItems
            };

            tripResults.innerHTML = `
                <div class="budget-summary-grid">
                    <div class="stat-card">
                        <div class="stat-label">Route</div>
                        <div class="stat-value" style="font-size:18px;">${safeHTML(origin)} → ${safeHTML(destination)}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Total Budget</div>
                        <div class="stat-value">₹${budget.toLocaleString("en-IN")}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Daily Budget</div>
                        <div class="stat-value">₹${dailyBudget.toLocaleString("en-IN")}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Duration</div>
                        <div class="stat-value">${days} Days</div>
                    </div>
                </div>

                <div class="inline-actions" style="justify-content:center; margin-bottom:20px;">
                    <button type="button" onclick="openSaveTripModal()">Save This Trip 💾</button>
                    <button type="button" class="btn-secondary" onclick="showPage('budget')">Optimize Budget 💰</button>
                    <button type="button" class="btn-secondary" onclick="showPage('packing')">Packing List 🎒</button>
                    <button type="button" class="btn-secondary" onclick="showPage('nearby')">Nearby Places 📍</button>
                    <button type="button" class="btn-secondary" onclick="showPage('weather')">Weather 🌤</button>
                    <button type="button" class="btn-secondary" onclick="showPage('route')">Route Map 🗺️</button>
                    <button type="button" class="btn-secondary" onclick="showPage('booking')">Flights &amp; Hotels ✈️</button>
                </div>

                <div class="feature-grid">${itineraryHTML}</div>
            `;

            // Render Route Explorer content & map
            routeResults.innerHTML = `
                <div class="budget-summary-grid">
                    <div class="stat-card"><div class="stat-label">From</div><div class="stat-value" style="font-size:18px;">${safeHTML(origin)}</div></div>
                    <div class="stat-card"><div class="stat-label">To</div><div class="stat-value" style="font-size:18px;">${safeHTML(destination)}</div></div>
                    <div class="stat-card"><div class="stat-label">Distance</div><div class="stat-value" style="font-size:20px;">${safeHTML(distanceText)}</div></div>
                    <div class="stat-card"><div class="stat-label">Estimated Drive</div><div class="stat-value" style="font-size:20px;">${safeHTML(durationText)}</div></div>
                </div>
                <p style="text-align:center; color: var(--text-muted); margin-top: 8px;">Route data: OpenStreetMap / OSRM</p>
            `;

            if (typeof L !== "undefined") {
                if (window.wanderWiseMap) {
                    window.wanderWiseMap.remove();
                    window.wanderWiseMap = null;
                }
                window.wanderWiseMap = L.map("routeMap");
                L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
                    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                }).addTo(window.wanderWiseMap);

                const startMarker = L.marker([start.lat, start.lon])
                    .addTo(window.wanderWiseMap)
                    .bindPopup("Starting point: " + safeHTML(origin));

                const endMarker = L.marker([end.lat, end.lon])
                    .addTo(window.wanderWiseMap)
                    .bindPopup("Destination: " + safeHTML(destination));

                if (routeGeometryCoords) {
                    const routeLine = L.polyline(routeGeometryCoords, {
                        color: "#42e8d5",
                        weight: 5
                    }).addTo(window.wanderWiseMap);
                    window.wanderWiseRouteBounds = routeLine.getBounds();
                } else {
                    const directLine = L.polyline([[start.lat, start.lon], [end.lat, end.lon]], {
                        color: "#42e8d5",
                        weight: 3,
                        dashArray: "8, 8"
                    }).addTo(window.wanderWiseMap);
                    window.wanderWiseRouteBounds = directLine.getBounds();
                }
                window.wanderWiseMap.fitBounds(window.wanderWiseRouteBounds, { padding: [30, 30] });
            }

            // Booking links
            const mapsLink = `https://www.google.com/maps/dir/?api=1&origin=${encodeURIComponent(origin)}&destination=${encodeURIComponent(destination)}`;
            const flightLink = `https://www.google.com/travel/flights?q=${encodeURIComponent("Flights from " + origin + " to " + destination)}`;
            const hotelLink = `https://www.booking.com/searchresults.html?ss=${encodeURIComponent(destination)}`;

            bookingResults.innerHTML = `
                <div class="feature-grid">
                    <div class="feature-card">
                        <h3>✈️ Book Flights</h3>
                        <p>Search flights from ${safeHTML(origin)} to ${safeHTML(destination)}.</p>
                        <a href="${flightLink}" target="_blank" rel="noopener">Search Flights →</a>
                    </div>

                    <div class="feature-card">
                        <h3>🏨 Book Hotels</h3>
                        <p>Find hotels and stays in ${safeHTML(destination)}.</p>
                        <a href="${hotelLink}" target="_blank" rel="noopener">Find Hotels →</a>
                    </div>

                    <div class="feature-card" style="text-align:left;">
                        <h3>🚆 Book Train Tickets</h3>
                        <p>Search Indian Railways trains and reserve seats.</p>
                        <label for="trainFrom">From Station / City</label>
                        <input id="trainFrom" value="${safeHTML(origin)}" placeholder="Enter starting station">
                        <label for="trainTo">To Station / City</label>
                        <input id="trainTo" value="${safeHTML(destination)}" placeholder="Enter destination station">
                        <label for="trainDate">Journey Date</label>
                        <input type="date" id="trainDate">
                        <button type="button" onclick="searchTrains()">Search Trains 🚆</button>
                    </div>
                </div>
                <div id="trainMessage"></div>
                <p style="text-align:center; margin-top: 20px;">
                    <a href="${mapsLink}" target="_blank" rel="noopener">Open Driving Route in Google Maps →</a>
                </p>
            `;

            showToast(`Trip to ${destination} generated!`);
        } catch (error) {
            tripResults.innerHTML = `
                <div class="budget-banner warning">
                    <strong>Unable to plan your trip:</strong> ${safeHTML(error.message)}
                </div>
                <p style="text-align:center; color:var(--text-muted);">Please check your city names and internet connection, then try again.</p>
            `;
        }
    });
}

function searchTrains() {
    const fromEl = document.getElementById("trainFrom");
    const toEl = document.getElementById("trainTo");
    const dateEl = document.getElementById("trainDate");
    const message = document.getElementById("trainMessage");
    if (!fromEl || !toEl || !dateEl || !message) return;

    const from = fromEl.value.trim();
    const to = toEl.value.trim();
    const date = dateEl.value;

    if (!from || !to || !date) {
        showToast("Please enter starting station, destination, and journey date.");
        return;
    }

    const selectedDate = new Date(date + "T00:00:00");
    if (selectedDate < new Date(new Date().toDateString())) {
        showToast("Please select today or a future journey date.");
        return;
    }

    message.innerHTML = `
        <div class="weather-card">
            <h3>🚆 Ready to book your train!</h3>
            <p>From: ${safeHTML(from)} → To: ${safeHTML(to)}</p>
            <p>Journey Date: ${safeHTML(date)}</p>
            <p>Continue to the official Indian Railways booking portal:</p>
            <a href="https://www.irctc.co.in/nget/train-search" target="_blank" rel="noopener">
                Book Train Tickets on IRCTC →
            </a>
        </div>
    `;
}

// =====================================================
// 2. AI TRAVEL ASSISTANT
// =====================================================

const chatMessagesEl = document.getElementById("chatMessages");
const assistantForm = document.getElementById("assistantForm");
const assistantInput = document.getElementById("assistantInput");
const assistantErrorEl = document.getElementById("assistantError");
const assistantSuggestionsEl = document.getElementById("assistantSuggestions");
const clearChatBtn = document.getElementById("clearChatBtn");
let assistantHistory = [];
let isAssistantSending = false;

function showAssistantFeedback(message) {
    if (assistantErrorEl) {
        assistantErrorEl.textContent = message;
        assistantErrorEl.classList.remove("hidden");
    }
    showToast(message);
}

function clearAssistantFeedback() {
    if (assistantErrorEl) {
        assistantErrorEl.textContent = "";
        assistantErrorEl.classList.add("hidden");
    }
}

function appendChatBubble(role, text, isTyping = false) {
    if (!chatMessagesEl) return null;
    const bubble = document.createElement("div");
    bubble.className = `chat-bubble ${role}`;
    if (isTyping) {
        bubble.innerHTML = `
            <span class="chat-meta">WanderWise Assistant</span>
            <div class="typing-dots" aria-label="Generating response">
                <span></span><span></span><span></span>
            </div>
        `;
    } else {
        const label = role === "user" ? "You" : "WanderWise Assistant (Rule-Based)";
        bubble.innerHTML = `<span class="chat-meta">${label}</span>${formatAssistantMarkdown(text)}`;
    }
    chatMessagesEl.appendChild(bubble);
    chatMessagesEl.scrollTop = chatMessagesEl.scrollHeight;
    return bubble;
}

function renderAssistantWelcome() {
    if (!chatMessagesEl) return;
    chatMessagesEl.innerHTML = "";
    assistantHistory = [];
    clearAssistantFeedback();
    appendChatBubble(
        "assistant",
        "Welcome to WanderWise! I'm your rule-based Travel Assistant (ready for future AI model integration).\nAsk me to recommend destinations, build a custom itinerary with your budget and days, suggest local dishes, or share transport and packing tips!"
    );
}

async function sendAssistantMessage(messageText, { fromInput = false } = {}) {
    if (isAssistantSending) return;

    const trimmed = String(messageText || "").trim();
    if (!trimmed) {
        showAssistantFeedback("Please type a travel question or destination before sending.");
        if (assistantInput) assistantInput.focus();
        return;
    }

    clearAssistantFeedback();
    isAssistantSending = true;

    const sendBtn = document.getElementById("assistantSendBtn");
    if (sendBtn) {
        sendBtn.disabled = true;
        sendBtn.textContent = "Sending...";
    }

    appendChatBubble("user", trimmed);
    const typingBubble = appendChatBubble("assistant", "", true);

    try {
        const data = await apiRequest("/api/chat", {
            method: "POST",
            body: JSON.stringify({
                message: trimmed,
                history: assistantHistory.slice(-6),
                context: window.currentTrip || {}
            })
        });

        if (!data || typeof data.reply !== "string" || !data.reply.trim()) {
            throw new Error("Received an empty or invalid JSON response from the assistant.");
        }

        if (typingBubble) typingBubble.remove();
        appendChatBubble("assistant", data.reply);
        assistantHistory.push({ role: "user", text: trimmed });
        assistantHistory.push({ role: "assistant", text: data.reply });

        // Clear the input only after a successful submission
        if (fromInput && assistantInput) {
            assistantInput.value = "";
        }

        if (Array.isArray(data.suggestions) && data.suggestions.length && assistantSuggestionsEl) {
            assistantSuggestionsEl.innerHTML = data.suggestions
                .map(q => `<button type="button" class="chip-btn" data-prompt="${safeHTML(q)}">${safeHTML(q)}</button>`)
                .join("");
        }
    } catch (err) {
        if (typingBubble) typingBubble.remove();
        appendChatBubble("assistant", `Sorry, I couldn't reach the assistant server: ${err.message}`);
    } finally {
        isAssistantSending = false;
        if (sendBtn) {
            sendBtn.disabled = false;
            sendBtn.textContent = "Send ➤";
        }
        if (assistantInput) assistantInput.focus();
    }
}

if (assistantForm) {
    renderAssistantWelcome();
    assistantForm.addEventListener("submit", event => {
        event.preventDefault();
        sendAssistantMessage(assistantInput.value, { fromInput: true });
    });
}

if (assistantInput) {
    assistantInput.addEventListener("input", () => {
        if (assistantInput.value.trim()) {
            clearAssistantFeedback();
        }
    });
    assistantInput.addEventListener("keydown", event => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            sendAssistantMessage(assistantInput.value, { fromInput: true });
        }
    });
}

if (assistantSuggestionsEl) {
    assistantSuggestionsEl.addEventListener("click", event => {
        const btn = event.target.closest(".chip-btn");
        if (!btn) return;
        const prompt = btn.dataset.prompt || btn.textContent;
        sendAssistantMessage(prompt, { fromInput: false });
    });
}

if (clearChatBtn) {
    clearChatBtn.addEventListener("click", () => {
        renderAssistantWelcome();
        showToast("Chat history cleared.");
    });
}

// =====================================================
// 3. SMART DESTINATION FINDER
// =====================================================

const finderForm = document.getElementById("finderForm");
const finderResults = document.getElementById("finderResults");

function useDestinationInPlanner(name, estimatedBudget, idealDays) {
    const daysNum = Number(idealDays) || 5;
    prefillDestinationAcrossTools(name, "", estimatedBudget, daysNum);
    showPage("planner");
    showToast(`Loaded ${name} into Trip Planner!`);
}

if (finderForm) {
    finderForm.addEventListener("submit", async event => {
        event.preventDefault();
        const travel_type = document.getElementById("finderType").value;
        const budget = Number(document.getElementById("finderBudget").value);
        const days = Number(document.getElementById("finderDays").value);
        const weather = document.getElementById("finderWeather").value;
        const scope = document.getElementById("finderScope").value;

        if (budget <= 0 || days < 1 || days > 30) {
            showToast("Please enter a positive budget and 1–30 travel days.");
            return;
        }

        finderResults.innerHTML = loaderHTML("Finding the best destinations for your preferences...");

        try {
            const data = await apiRequest("/api/destinations/recommend", {
                method: "POST",
                body: JSON.stringify({ travel_type, budget, days, weather, scope })
            });

            if (!data.recommendations || !data.recommendations.length) {
                finderResults.innerHTML = `<p class="empty-state">No matching destinations found. Try broadening your filters.</p>`;
                return;
            }

            const cardsHTML = data.recommendations.map(dest => {
                const attractionsList = dest.attractions.slice(0, 4).map(a => safeHTML(a)).join(", ");
                const reasonsHTML = dest.match_reasons.map(r => `<span class="tag-pill">${safeHTML(r)}</span>`).join("");
                const scopeLabel = dest.scope === "domestic" ? "India" : "International";

                return `
                    <article class="dest-card">
                        <div class="dest-img-wrap">
                            <img src="${safeHTML(dest.image)}" alt="${safeHTML(dest.name)}" loading="lazy"
                                 onerror="this.style.display='none'">
                            <span class="dest-badge">${scopeLabel} • ${safeHTML(dest.country)}</span>
                        </div>
                        <div class="dest-body">
                            <h3>${safeHTML(dest.name)}</h3>
                            <p>${safeHTML(dest.description)}</p>
                            <div class="tag-list">${reasonsHTML}</div>
                            <div class="dest-metrics">
                                <span>💰 Est. ₹${dest.estimated_budget.toLocaleString("en-IN")}</span>
                                <span>🕒 Ideal: ${safeHTML(dest.recommended_duration)}</span>
                            </div>
                            <p style="font-size:13px; color:var(--text-muted);">
                                <strong>Popular Attractions:</strong> ${attractionsList}
                            </p>
                            <p style="font-size:12.5px; color:var(--accent);">
                                Best time: ${safeHTML(dest.best_time)}
                            </p>
                            <button type="button" onclick="useDestinationInPlanner('${safeHTML(dest.name)}', ${dest.estimated_budget}, ${days})">
                                Use in Trip Planner →
                            </button>
                        </div>
                    </article>
                `;
            }).join("");

            finderResults.innerHTML = `
                <div class="dest-grid">${cardsHTML}</div>
                <div class="disclaimer-box">${safeHTML(data.note)}</div>
            `;
        } catch (err) {
            finderResults.innerHTML = `<div class="budget-banner warning">${safeHTML(err.message)}</div>`;
        }
    });
}

// =====================================================
// 4. BUDGET OPTIMIZER
// =====================================================

const budgetForm = document.getElementById("budgetForm");
const budgetResults = document.getElementById("budgetResults");
const budgetValidationError = document.getElementById("budgetValidationError");

function showBudgetValidationError(msg) {
    if (budgetValidationError) {
        budgetValidationError.textContent = msg;
        budgetValidationError.classList.remove("hidden");
    }
    showToast(msg);
}

function clearBudgetValidationError() {
    if (budgetValidationError) {
        budgetValidationError.textContent = "";
        budgetValidationError.classList.add("hidden");
    }
}

if (budgetForm) {
    budgetForm.addEventListener("input", () => clearBudgetValidationError());

    budgetForm.addEventListener("submit", async event => {
        event.preventDefault();
        const origin = document.getElementById("budgetOrigin").value.trim();
        const destination = document.getElementById("budgetDestination").value.trim();
        const travelersRaw = document.getElementById("budgetTravelers").value.trim();
        const daysRaw = document.getElementById("budgetDays").value.trim();
        const amountRaw = document.getElementById("budgetAmount").value.trim();
        const travelers = Number(travelersRaw);
        const days = Number(daysRaw);
        const total_budget = Number(amountRaw);
        const preference = document.getElementById("budgetPreference").value;
        const calcBtn = document.getElementById("calculateBudgetBtn");

        if (!origin) {
            showBudgetValidationError("Please enter your starting location.");
            document.getElementById("budgetOrigin").focus();
            return;
        }
        if (!destination) {
            showBudgetValidationError("Please enter your destination.");
            document.getElementById("budgetDestination").focus();
            return;
        }
        if (!Number.isInteger(travelers) || travelers < 1 || travelers > 50) {
            showBudgetValidationError("Please enter a valid number of travellers (1 to 50).");
            document.getElementById("budgetTravelers").focus();
            return;
        }
        if (!Number.isInteger(days) || days < 1 || days > 60) {
            showBudgetValidationError("Please enter a valid number of travel days (1 to 60).");
            document.getElementById("budgetDays").focus();
            return;
        }
        if (!Number.isFinite(total_budget) || total_budget <= 0) {
            showBudgetValidationError("Please enter a positive available budget in INR.");
            document.getElementById("budgetAmount").focus();
            return;
        }

        clearBudgetValidationError();
        if (calcBtn) {
            calcBtn.disabled = true;
            calcBtn.textContent = "Calculating Budget...";
        }
        budgetResults.innerHTML = loaderHTML(`Calculating ${preference} budget estimate for ${origin} → ${destination}...`);

        try {
            const data = await apiRequest("/api/budget/optimize", {
                method: "POST",
                body: JSON.stringify({ origin, destination, travelers, days, total_budget, preference })
            });

            const statusBadge = data.is_over_budget
                ? `<span class="status-pill over">Over Budget</span>`
                : `<span class="status-pill ok">Within Budget</span>`;

            const statusBanner = data.is_over_budget
                ? `<div class="budget-banner warning">${statusBadge} Estimated trip cost (₹${data.estimated_total.toLocaleString("en-IN")}) exceeds your budget by ₹${Math.abs(data.remaining_budget).toLocaleString("en-IN")}.</div>`
                : `<div class="budget-banner ok">${statusBadge} Estimated trip cost fits your budget with ₹${data.remaining_budget.toLocaleString("en-IN")} remaining.</div>`;

            const breakdownHTML = data.categories.map(cat => `
                <div class="breakdown-row">
                    <div class="breakdown-row-head">
                        <span>${safeHTML(cat.icon || "💠")} <strong>${safeHTML(cat.label)}</strong> (${cat.percent}%)</span>
                        <span>₹${cat.amount.toLocaleString("en-IN")}</span>
                    </div>
                    ${cat.formula ? `<div style="font-size:12px; color:var(--text-muted); margin-bottom:6px;">${safeHTML(cat.formula)}</div>` : ""}
                    <div class="breakdown-bar-track">
                        <div class="breakdown-bar-fill" style="width:${Math.min(100, cat.percent)}%"></div>
                    </div>
                </div>
            `).join("");

            const tipsHTML = data.suggestions.map(tip => `<li>${safeHTML(tip)}</li>`).join("");
            const routeSummary = data.route_distance_km
                ? `${safeHTML(data.origin)} → ${safeHTML(data.destination)} (~${data.route_distance_km.toLocaleString("en-IN")} km one-way • ${safeHTML(data.transport_mode)})`
                : `${safeHTML(data.origin)} → ${safeHTML(data.destination)}`;

            budgetResults.innerHTML = `
                <div class="results-fade-in">
                    ${statusBanner}
                    <div class="budget-summary-grid">
                        <div class="stat-card">
                            <div class="stat-label">Total Estimated Cost</div>
                            <div class="stat-value">₹${data.estimated_total.toLocaleString("en-IN")}</div>
                        </div>
                        <div class="stat-card">
                            <div class="stat-label">Cost Per Person</div>
                            <div class="stat-value">₹${data.per_person_cost.toLocaleString("en-IN")}</div>
                        </div>
                        <div class="stat-card">
                            <div class="stat-label">Cost Per Day</div>
                            <div class="stat-value">₹${data.cost_per_day.toLocaleString("en-IN")}</div>
                        </div>
                        <div class="stat-card">
                            <div class="stat-label">Available Budget</div>
                            <div class="stat-value">₹${data.user_budget.toLocaleString("en-IN")}</div>
                        </div>
                        <div class="stat-card">
                            <div class="stat-label">${data.is_over_budget ? "Over Budget By" : "Remaining Budget"}</div>
                            <div class="stat-value ${data.is_over_budget ? "over" : "ok"}">
                                ${data.is_over_budget ? "-" : ""}₹${Math.abs(data.remaining_budget).toLocaleString("en-IN")}
                            </div>
                        </div>
                    </div>

                    <div class="glass-subpanel">
                        <h3>📊 Category-Wise Expense Breakdown (${safeHTML(data.preference.toUpperCase())} Style • ${data.travelers} Travellers • ${data.days} Days)</h3>
                        <p style="font-size:13px; color:var(--text-muted); margin-bottom:14px;">Route: ${routeSummary} (${safeHTML(data.distance_source || "Approximate estimate")})</p>
                        <div class="breakdown-list">${breakdownHTML}</div>
                    </div>

                    <div class="glass-subpanel">
                        <h3>💡 Personalized Money-Saving Suggestions</h3>
                        <ul class="tips-list">${tipsHTML}</ul>
                    </div>

                    <div class="disclaimer-box">ℹ️ <strong>Estimate Notice:</strong> ${safeHTML(data.disclaimer)}</div>
                </div>
            `;
        } catch (err) {
            budgetResults.innerHTML = `<div class="budget-banner warning">${safeHTML(err.message)}</div>`;
        } finally {
            if (calcBtn) {
                calcBtn.disabled = false;
                calcBtn.textContent = "Calculate My Travel Budget 💰";
            }
        }
    });
}

// =====================================================
// 5. SMART PACKING LIST
// =====================================================

const PACKING_STORAGE_KEY = "wanderwise_packing_v1";
const packingForm = document.getElementById("packingForm");
const packingWorkspace = document.getElementById("packingWorkspace");

let packingState = loadPackingState();

function loadPackingState() {
    try {
        const raw = localStorage.getItem(PACKING_STORAGE_KEY);
        return raw ? JSON.parse(raw) : null;
    } catch (_) {
        return null;
    }
}

function savePackingState() {
    if (packingState) {
        localStorage.setItem(PACKING_STORAGE_KEY, JSON.stringify(packingState));
    } else {
        localStorage.removeItem(PACKING_STORAGE_KEY);
    }
}

function renderPackingWorkspace() {
    if (!packingWorkspace) return;
    if (!packingState || !packingState.categories || !packingState.categories.length) {
        packingWorkspace.innerHTML = `<p class="empty-state">Fill out your destination and trip details above to generate your smart packing checklist.</p>`;
        return;
    }

    let totalItems = 0;
    let packedItems = 0;
    packingState.categories.forEach(cat => {
        cat.items.forEach(item => {
            totalItems += 1;
            if (item.packed) packedItems += 1;
        });
    });

    const percent = totalItems ? Math.round((packedItems / totalItems) * 100) : 0;

    const categoryOptions = packingState.categories
        .map(c => `<option value="${safeHTML(c.id)}">${safeHTML(c.name)}</option>`)
        .join("");

    const categoriesHTML = packingState.categories.map(cat => {
        const itemsHTML = cat.items.map(item => `
            <li class="packing-item ${item.packed ? "checked" : ""}">
                <label>
                    <input type="checkbox" ${item.packed ? "checked" : ""}
                           onchange="togglePackingItem('${safeHTML(cat.id)}', '${safeHTML(item.id)}')">
                    <span>${safeHTML(item.text)}</span>
                </label>
                <button type="button" class="icon-delete-btn" title="Remove item"
                        onclick="removePackingItem('${safeHTML(cat.id)}', '${safeHTML(item.id)}')">✕</button>
            </li>
        `).join("");

        return `
            <div class="packing-category-card">
                <h3>${safeHTML(cat.name)} (${cat.items.filter(i => i.packed).length}/${cat.items.length})</h3>
                <ul class="packing-items-list">
                    ${itemsHTML || '<li style="color:var(--text-muted); font-size:13px;">No items in this category.</li>'}
                </ul>
            </div>
        `;
    }).join("");

    packingWorkspace.innerHTML = `
        <div class="packing-progress-card">
            <div class="packing-progress-head">
                <div>
                    <h3 style="color:var(--accent);">Checklist for ${safeHTML(packingState.destination)} (${packingState.days} days)</h3>
                    <small style="color:var(--text-muted);">
                        ${safeHTML(packingState.weather)} weather • ${safeHTML(packingState.travel_type)} • ${safeHTML(packingState.season)} • Saved locally
                    </small>
                </div>
                <div class="inline-actions" style="margin-top:0;">
                    <span class="info-pill">${packedItems} / ${totalItems} packed (${percent}%)</span>
                    <button type="button" class="btn-small btn-secondary-action" onclick="resetPackingChecks()">Reset Checklist</button>
                </div>
            </div>
            <div class="progress-track">
                <div class="progress-fill" style="width:${percent}%"></div>
            </div>
        </div>

        <form class="add-item-bar" onsubmit="addCustomPackingItem(event)">
            <select id="customPackCategory">${categoryOptions}</select>
            <input id="customPackInput" type="text" placeholder="Add a custom item (e.g. Sunglasses case, Trekking poles)..." required>
            <button type="submit" class="btn-small">+ Add Item</button>
        </form>

        <div class="packing-categories-grid">${categoriesHTML}</div>
    `;
}

function togglePackingItem(catId, itemId) {
    if (!packingState) return;
    const cat = packingState.categories.find(c => c.id === catId);
    if (!cat) return;
    const item = cat.items.find(i => i.id === itemId);
    if (item) {
        item.packed = !item.packed;
        savePackingState();
        renderPackingWorkspace();
    }
}

function removePackingItem(catId, itemId) {
    if (!packingState) return;
    const cat = packingState.categories.find(c => c.id === catId);
    if (!cat) return;
    cat.items = cat.items.filter(i => i.id !== itemId);
    savePackingState();
    renderPackingWorkspace();
}

function addCustomPackingItem(event) {
    event.preventDefault();
    if (!packingState) return;
    const catId = document.getElementById("customPackCategory").value;
    const input = document.getElementById("customPackInput");
    const text = input.value.trim();
    if (!text) return;

    const cat = packingState.categories.find(c => c.id === catId);
    if (!cat) return;
    cat.items.push({
        id: "custom_" + Date.now(),
        text,
        packed: false
    });
    savePackingState();
    renderPackingWorkspace();
    showToast("Added custom packing item.");
}

function resetPackingChecks() {
    if (!packingState) return;
    packingState.categories.forEach(cat => {
        cat.items.forEach(item => {
            item.packed = false;
        });
    });
    savePackingState();
    renderPackingWorkspace();
    showToast("Checklist ticks reset.");
}

if (packingForm) {
    renderPackingWorkspace();
    packingForm.addEventListener("submit", async event => {
        event.preventDefault();
        const destination = document.getElementById("packingDestination").value.trim();
        const days = Number(document.getElementById("packingDays").value);
        const weather = document.getElementById("packingWeather").value;
        const travel_type = document.getElementById("packingType").value;
        const season = document.getElementById("packingSeason").value;

        if (!destination || days < 1 || days > 60) {
            showToast("Please enter a valid destination and number of days.");
            return;
        }

        packingWorkspace.innerHTML = loaderHTML("Generating your customized packing checklist...");

        try {
            const data = await apiRequest("/api/packing/generate", {
                method: "POST",
                body: JSON.stringify({ destination, days, weather, travel_type, season })
            });

            packingState = {
                destination: data.destination,
                days: data.days,
                weather: data.weather,
                travel_type: data.travel_type,
                season: data.season,
                categories: data.categories.map(cat => ({
                    id: cat.id,
                    name: cat.name,
                    items: cat.items.map((text, idx) => ({
                        id: `${cat.id}_${idx}_${Date.now()}`,
                        text,
                        packed: false
                    }))
                }))
            };

            savePackingState();
            renderPackingWorkspace();
            showToast("Smart packing checklist ready!");
        } catch (err) {
            packingWorkspace.innerHTML = `<div class="budget-banner warning">${safeHTML(err.message)}</div>`;
        }
    });
}

// =====================================================
// 6. SAVED TRIPS & TRAVEL DIARY (LOCALSTORAGE + DB-READY)
// =====================================================

/**
 * Storage abstraction structured so a backend database API
 * (e.g. GET/POST/PATCH/DELETE /api/trips) can replace localStorage later.
 */
const TripStorageService = {
    STORAGE_KEY: "wanderwise_saved_trips_v1",

    getAll() {
        try {
            const raw = localStorage.getItem(this.STORAGE_KEY);
            return raw ? JSON.parse(raw) : [];
        } catch (_) {
            return [];
        }
    },

    _saveAll(trips) {
        localStorage.setItem(this.STORAGE_KEY, JSON.stringify(trips));
    },

    create(tripData) {
        const trips = this.getAll();
        const record = {
            id: "trip_" + Date.now(),
            createdAt: new Date().toISOString(),
            rating: 0,
            notes: "",
            diaryEntries: [],
            itineraryItems: [],
            ...tripData
        };
        trips.unshift(record);
        this._saveAll(trips);
        return record;
    },

    update(tripId, patch) {
        const trips = this.getAll();
        const idx = trips.findIndex(t => t.id === tripId);
        if (idx === -1) return null;
        trips[idx] = { ...trips[idx], ...patch };
        this._saveAll(trips);
        return trips[idx];
    },

    remove(tripId) {
        const trips = this.getAll().filter(t => t.id !== tripId);
        this._saveAll(trips);
    },

    addDiaryEntry(tripId, title, text) {
        const trips = this.getAll();
        const trip = trips.find(t => t.id === tripId);
        if (!trip) return null;
        trip.diaryEntries = trip.diaryEntries || [];
        trip.diaryEntries.unshift({
            id: "entry_" + Date.now(),
            date: new Date().toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }),
            title,
            text
        });
        this._saveAll(trips);
        return trip;
    }
};

let pendingDeleteTripId = null;

function renderSavedTrips() {
    const container = document.getElementById("savedTripsList");
    if (!container) return;

    const trips = TripStorageService.getAll();
    if (!trips.length) {
        container.innerHTML = `<p class="empty-state">No saved trips yet. Generate a trip in the Trip Planner and click "Save This Trip", or add one manually above!</p>`;
        return;
    }

    container.innerHTML = `<div class="saved-trips-grid">${trips.map(trip => {
        const stars = [1, 2, 3, 4, 5].map(num => `
            <button type="button" class="star-btn ${num <= (trip.rating || 0) ? "filled" : ""}"
                    onclick="setTripRating('${safeHTML(trip.id)}', ${num})"
                    aria-label="Rate ${num} stars">★</button>
        `).join("");

        const itineraryHTML = (trip.itineraryItems && trip.itineraryItems.length)
            ? trip.itineraryItems.map(item => `<div><strong>Day ${item.day}:</strong> ${safeHTML(item.summary)}</div>`).join("")
            : `<div>${safeHTML(trip.days || 1)}-day plan for ${safeHTML(trip.destination)}</div>`;

        const diaryHTML = (trip.diaryEntries && trip.diaryEntries.length)
            ? trip.diaryEntries.map(e => `
                <div class="diary-entry">
                    <small>${safeHTML(e.date)} — ${safeHTML(e.title)}</small>
                    <p>${safeHTML(e.text)}</p>
                </div>
            `).join("")
            : `<p style="font-size:13px; color:var(--text-muted); margin-top:6px;">No travel memories added yet.</p>`;

        const deleteControls = pendingDeleteTripId === trip.id
            ? `
                <button type="button" class="btn-small btn-danger" onclick="confirmDeleteTrip('${safeHTML(trip.id)}')">Confirm Delete</button>
                <button type="button" class="btn-small btn-secondary-action" onclick="cancelDeleteTrip()">Cancel</button>
              `
            : `<button type="button" class="btn-small btn-danger" onclick="requestDeleteTrip('${safeHTML(trip.id)}')">Delete Trip</button>`;

        return `
            <article class="saved-trip-card">
                <div class="saved-trip-header">
                    <div>
                        <h3>${safeHTML(trip.title)}</h3>
                        <p style="font-size:13.5px; color:var(--text-muted);">
                            📍 ${trip.origin ? safeHTML(trip.origin) + " → " : ""}${safeHTML(trip.destination)}
                        </p>
                    </div>
                    <div class="star-rating" title="Rate this trip">${stars}</div>
                </div>

                <div class="dest-metrics">
                    <span>📅 ${safeHTML(trip.dates || "Flexible dates")}</span>
                    <span>💰 ₹${Number(trip.budget || 0).toLocaleString("en-IN")}</span>
                    <span>🕒 ${trip.days || 1} days</span>
                </div>

                <div class="itinerary-preview-box">${itineraryHTML}</div>

                <div>
                    <label for="notes_${safeHTML(trip.id)}" style="margin-top:0;">Personal Notes</label>
                    <textarea id="notes_${safeHTML(trip.id)}" rows="2" placeholder="Add trip notes...">${safeHTML(trip.notes || "")}</textarea>
                    <div class="inline-actions" style="margin-top:8px;">
                        <button type="button" class="btn-small" onclick="saveTripNotes('${safeHTML(trip.id)}')">Save Notes</button>
                        <button type="button" class="btn-small btn-secondary-action"
                                onclick="useDestinationInPlanner('${safeHTML(trip.destination)}', ${Number(trip.budget || 15000)}, ${Number(trip.days || 4)})">
                            Open in Planner
                        </button>
                        ${deleteControls}
                    </div>
                </div>

                <div class="diary-section">
                    <strong style="color:var(--accent); font-size:14px;">📖 Travel Diary &amp; Memories</strong>
                    <form onsubmit="submitDiaryEntry(event, '${safeHTML(trip.id)}')" style="margin-top:8px; gap:8px;">
                        <input id="diaryTitle_${safeHTML(trip.id)}" type="text" placeholder="Memory title (e.g. Sunset at Fort Aguada)" required>
                        <textarea id="diaryText_${safeHTML(trip.id)}" rows="2" placeholder="Write your memory..." required></textarea>
                        <button type="submit" class="btn-small" style="margin-top:4px;">+ Add Memory</button>
                    </form>
                    ${diaryHTML}
                </div>
            </article>
        `;
    }).join("")}</div>`;
}

function setTripRating(tripId, rating) {
    TripStorageService.update(tripId, { rating });
    renderSavedTrips();
    showToast(`Rated trip ${rating}/5 stars.`);
}

function saveTripNotes(tripId) {
    const textarea = document.getElementById(`notes_${tripId}`);
    if (!textarea) return;
    TripStorageService.update(tripId, { notes: textarea.value.trim() });
    showToast("Trip notes updated!");
}

function submitDiaryEntry(event, tripId) {
    event.preventDefault();
    const titleEl = document.getElementById(`diaryTitle_${tripId}`);
    const textEl = document.getElementById(`diaryText_${tripId}`);
    const title = titleEl.value.trim();
    const text = textEl.value.trim();
    if (!title || !text) return;
    TripStorageService.addDiaryEntry(tripId, title, text);
    renderSavedTrips();
    showToast("Memory added to your Travel Diary!");
}

function requestDeleteTrip(tripId) {
    pendingDeleteTripId = tripId;
    renderSavedTrips();
}

function cancelDeleteTrip() {
    pendingDeleteTripId = null;
    renderSavedTrips();
}

function confirmDeleteTrip(tripId) {
    TripStorageService.remove(tripId);
    pendingDeleteTripId = null;
    renderSavedTrips();
    showToast("Trip deleted.");
}

// Modal for saving generated trip
const saveTripModal = document.getElementById("saveTripModal");
const saveTripModalForm = document.getElementById("saveTripModalForm");
const closeSaveModalBtn = document.getElementById("closeSaveModalBtn");

function openSaveTripModal() {
    if (!window.currentTrip || !saveTripModal) return;
    document.getElementById("modalTripTitle").value = `${window.currentTrip.days}-Day ${window.currentTrip.destination} Trip`;
    document.getElementById("modalTripDates").value = "Upcoming Trip";
    document.getElementById("modalTripNotes").value = "";
    saveTripModal.classList.remove("hidden");
}

if (closeSaveModalBtn) {
    closeSaveModalBtn.addEventListener("click", () => {
        saveTripModal.classList.add("hidden");
    });
}

if (saveTripModalForm) {
    saveTripModalForm.addEventListener("submit", event => {
        event.preventDefault();
        if (!window.currentTrip) return;
        const title = document.getElementById("modalTripTitle").value.trim();
        const dates = document.getElementById("modalTripDates").value.trim();
        const notes = document.getElementById("modalTripNotes").value.trim();
        if (!title || !dates) return;

        TripStorageService.create({
            title,
            dates,
            notes,
            origin: window.currentTrip.origin,
            destination: window.currentTrip.destination,
            budget: window.currentTrip.budget,
            days: window.currentTrip.days,
            itineraryItems: window.currentTrip.itineraryItems
        });

        saveTripModal.classList.add("hidden");
        renderSavedTrips();
        showToast("Trip saved to Saved Trips!");
    });
}

// Manual Trip Form
const toggleManualTripBtn = document.getElementById("toggleManualTripBtn");
const cancelManualTripBtn = document.getElementById("cancelManualTripBtn");
const manualTripForm = document.getElementById("manualTripForm");

if (toggleManualTripBtn && manualTripForm) {
    toggleManualTripBtn.addEventListener("click", () => {
        manualTripForm.classList.toggle("hidden");
    });
}

if (cancelManualTripBtn && manualTripForm) {
    cancelManualTripBtn.addEventListener("click", () => {
        manualTripForm.classList.add("hidden");
    });
}

if (manualTripForm) {
    manualTripForm.addEventListener("submit", event => {
        event.preventDefault();
        const title = document.getElementById("manualTripTitle").value.trim();
        const origin = document.getElementById("manualTripOrigin").value.trim();
        const destination = document.getElementById("manualTripDestination").value.trim();
        const dates = document.getElementById("manualTripDates").value.trim();
        const budget = Number(document.getElementById("manualTripBudget").value);
        const days = Number(document.getElementById("manualTripDays").value);
        const notes = document.getElementById("manualTripNotes").value.trim();

        if (!title || !destination || !dates || budget <= 0 || days < 1) {
            showToast("Please complete all required trip fields.");
            return;
        }

        TripStorageService.create({ title, origin, destination, dates, budget, days, notes });
        manualTripForm.reset();
        manualTripForm.classList.add("hidden");
        renderSavedTrips();
        showToast("Trip added to your Saved Trips!");
    });
}

renderSavedTrips();

// =====================================================
// 7. NEARBY PLACES EXPLORER
// =====================================================

const nearbyForm = document.getElementById("nearbyForm");
const nearbyFilterPills = document.getElementById("nearbyFilterPills");
const nearbyStatus = document.getElementById("nearbyStatus");
const nearbyResults = document.getElementById("nearbyResults");
const nearbyMapEl = document.getElementById("nearbyMap");

async function searchNearbyPlaces() {
    const destInput = document.getElementById("nearbyDestination");
    const catSelect = document.getElementById("nearbyCategory");
    const queryInput = document.getElementById("nearbyQuery");
    if (!destInput || !catSelect) return;

    const destination = destInput.value.trim();
    const category = catSelect.value;
    const query = queryInput ? queryInput.value.trim() : "";

    if (nearbyFilterPills) {
        nearbyFilterPills.querySelectorAll(".chip-btn").forEach(btn => {
            btn.classList.toggle("active-chip", btn.dataset.category === category);
        });
    }

    if (!destination) {
        showToast("Please enter a destination to search nearby places.");
        return;
    }

    nearbyStatus.innerHTML = loaderHTML(`Searching OpenStreetMap places near ${destination}...`);
    nearbyResults.innerHTML = "";

    try {
        const url = `/api/nearby?destination=${encodeURIComponent(destination)}&category=${encodeURIComponent(category)}&query=${encodeURIComponent(query)}`;
        const data = await apiRequest(url);

        if (!data.places || !data.places.length) {
            nearbyStatus.innerHTML = `<p class="empty-state">No matching places were found in OpenStreetMap for "${safeHTML(destination)}". Try "All Categories" or clear your keyword filter.</p>`;
            if (nearbyMapEl) nearbyMapEl.classList.add("hidden");
            return;
        }

        nearbyStatus.innerHTML = `
            <p style="text-align:center; color:var(--accent); font-weight:600;">
                Found ${data.count} places near ${safeHTML(data.destination)}
            </p>
            <p style="text-align:center; font-size:12.5px; color:var(--text-muted);">
                ${safeHTML(data.attribution)}
            </p>
        `;

        // Render interactive Leaflet map
        if (typeof L !== "undefined" && nearbyMapEl) {
            nearbyMapEl.classList.remove("hidden");
            if (window.nearbyMap) {
                window.nearbyMap.remove();
                window.nearbyMap = null;
            }
            window.nearbyMap = L.map("nearbyMap");
            L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
                attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
            }).addTo(window.nearbyMap);

            const latLngs = [[data.center.lat, data.center.lon]];
            L.circleMarker([data.center.lat, data.center.lon], {
                radius: 9,
                color: "#ffffff",
                fillColor: "#ff5e7e",
                fillOpacity: 0.95
            }).addTo(window.nearbyMap).bindPopup(`<strong>Center: ${safeHTML(data.destination)}</strong>`);

            data.places.forEach(place => {
                latLngs.push([place.lat, place.lon]);
                const addrLine = place.address ? `<br>${safeHTML(place.address)}` : "";
                L.marker([place.lat, place.lon])
                    .addTo(window.nearbyMap)
                    .bindPopup(
                        `<strong>${safeHTML(place.name)}</strong><br>${safeHTML(place.category)} • ${place.distance_km} km${addrLine}<br><a href="${safeHTML(place.google_maps_url)}" target="_blank" rel="noopener">Directions →</a>`
                    );
            });

            window.nearbyMapBounds = L.latLngBounds(latLngs);
            window.nearbyMap.fitBounds(window.nearbyMapBounds, { padding: [30, 30] });
            setTimeout(() => window.nearbyMap.invalidateSize(), 200);
        }

        const cardsHTML = data.places.map(place => `
            <article class="nearby-card">
                <div class="saved-trip-header">
                    <h3>${safeHTML(place.name)}</h3>
                    <span class="tag-pill">${safeHTML(place.category)}</span>
                </div>
                <div class="nearby-card-meta">📏 ~${place.distance_km} km from center</div>
                ${place.address ? `<div class="nearby-card-meta">📍 ${safeHTML(place.address)}</div>` : ""}
                ${place.cuisine ? `<div class="nearby-card-meta">🍽 Cuisine: ${safeHTML(place.cuisine)}</div>` : ""}
                ${place.website ? `<div class="nearby-card-meta"><a href="${safeHTML(place.website)}" target="_blank" rel="noopener">Official Website ↗</a></div>` : ""}
                <a class="btn btn-small" style="margin-top:auto;" href="${safeHTML(place.google_maps_url)}" target="_blank" rel="noopener">
                    Directions in Google Maps 🧭
                </a>
            </article>
        `).join("");

        nearbyResults.innerHTML = `<div class="nearby-grid">${cardsHTML}</div>`;
    } catch (err) {
        if (nearbyMapEl) nearbyMapEl.classList.add("hidden");
        nearbyStatus.innerHTML = `<div class="budget-banner warning">${safeHTML(err.message)}</div>`;
    }
}

if (nearbyForm) {
    nearbyForm.addEventListener("submit", event => {
        event.preventDefault();
        searchNearbyPlaces();
    });
}

if (nearbyFilterPills) {
    nearbyFilterPills.addEventListener("click", event => {
        const pill = event.target.closest(".chip-btn");
        if (!pill) return;
        const category = pill.dataset.category;
        document.getElementById("nearbyCategory").value = category;
        nearbyFilterPills.querySelectorAll(".chip-btn").forEach(btn => {
            btn.classList.toggle("active-chip", btn === pill);
        });
        if (document.getElementById("nearbyDestination").value.trim()) {
            searchNearbyPlaces();
        }
    });
}
