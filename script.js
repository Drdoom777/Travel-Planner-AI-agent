// =====================================================
// WANDERWISE — FRONTEND APPLICATION LOGIC
// =====================================================

// Flask backend base URL (supports both VS Code Live Server on :5500 and Flask on :5000)
const API_BASE_URL =
    window.location.hostname === "localhost" && window.location.port === "5000"
        ? "http://localhost:5000"
        : "http://127.0.0.1:5000";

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

async function apiRequest(endpoint, options = {}) {
    const url = endpoint.startsWith("http") ? endpoint : `${API_BASE_URL}${endpoint}`;
    const defaultHeaders = options.body ? { "Content-Type": "application/json" } : {};

    let response;
    try {
        response = await fetch(url, {
            ...options,
            headers: {
                ...defaultHeaders,
                ...(options.headers || {})
            }
        });
    } catch (err) {
        if (err && err.name === "AbortError") {
            throw err;
        }
        throw new Error(
            `Cannot connect to the Flask backend at ${API_BASE_URL}. Start it with 'python app.py' in a separate terminal.`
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
                `Request failed (HTTP 405 - Method Not Allowed) at ${url}. Ensure Flask ('python app.py') is running on port 5000.`
            );
        }
        throw new Error(data.error || `Request failed (HTTP ${response.status}).`);
    }
    return data;
}

async function geocodePlace(place) {
    // Prefer Flask cached geocoder on API_BASE_URL; fallback to Nominatim directly.
    try {
        const res = await fetch(`${API_BASE_URL}/api/geocode?q=${encodeURIComponent(place)}`);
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
        const destIds = ["destination", "budgetDestination", "packingDestination", "nearbyDestination", "quickWeatherInput", "flightTo", "busTo", "trainTo", "hotelCity"];
        destIds.forEach(id => {
            const el = document.getElementById(id);
            if (el) el.value = destination;
        });
    }
    if (origin) {
        ["origin", "budgetOrigin", "flightFrom", "busFrom", "trainFrom"].forEach(id => {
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

function showPage(pageId, { skipScroll = false } = {}) {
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
    const ourTeamLink = document.getElementById("navOurTeamLink");
    if (ourTeamLink) {
        ourTeamLink.classList.remove("active-nav");
    }

    const navLinks = document.getElementById("navLinks");
    const navToggle = document.getElementById("navToggle");
    if (navLinks && navLinks.classList.contains("open")) {
        navLinks.classList.remove("open");
        if (navToggle) navToggle.setAttribute("aria-expanded", "false");
    }

    if (!skipScroll) {
        window.scrollTo({ top: 0, behavior: "smooth" });
    }

    if (typeof activatePageAnimations === "function") {
        activatePageAnimations(pageId);
    }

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

const navOurTeamLink = document.getElementById("navOurTeamLink");
if (navOurTeamLink) {
    navOurTeamLink.addEventListener("click", event => {
        event.preventDefault();
        showPage("home", { skipScroll: true });
        document.querySelectorAll(".nav-links a").forEach(link => {
            link.classList.toggle("active-nav", link === navOurTeamLink);
        });
        const teamSection = document.getElementById("ourTeamSection");
        if (teamSection) {
            setTimeout(() => {
                teamSection.scrollIntoView({ behavior: "smooth", block: "start" });
            }, 40);
        }
    });
}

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

        if (typeof updateWeatherAnimation === "function") {
            updateWeatherAnimation(current.weather_code);
        }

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
        const startDateInput = document.getElementById("plannerStartDate")?.value || "";
        const travelersCount = Math.max(1, Math.min(20, Number(document.getElementById("plannerTravelers")?.value || 1)));

        if (!origin || !destination || budget <= 0 || days < 1 || days > 30) {
            showToast("Please enter valid travel details (1–30 days, positive budget).");
            return;
        }

        let formattedDates = "Flexible Dates";
        let endDateInput = "";
        if (startDateInput) {
            const parsedStart = new Date(startDateInput + "T00:00:00");
            const todayMidnight = new Date(new Date().toDateString());
            if (Number.isNaN(parsedStart.getTime()) || parsedStart < todayMidnight) {
                showToast("Departure date cannot be in the past.");
                return;
            }
            const computedEnd = new Date(parsedStart);
            computedEnd.setDate(computedEnd.getDate() + Math.max(0, days - 1));
            endDateInput = formatLocalYYYYMMDD(computedEnd);
            formattedDates = startDateInput === endDateInput
                ? startDateInput
                : `${startDateInput} to ${endDateInput}`;
        }

        const tripResults = document.getElementById("tripResults");
        const routeResults = document.getElementById("routeResults");
        const bookingResults = document.getElementById("bookingResults");

        showPage("trip");
        tripResults.innerHTML = loaderHTML(`Planning your ${days}-day adventure from ${origin} to ${destination}...`);
        routeResults.innerHTML = loaderHTML("Calculating your driving route...");
        bookingResults.innerHTML = loaderHTML("Preparing your booking links...");

        try {
            // 1. Generate destination-specific, unique-per-day, budget-aware itinerary from unified Flask engine
            const genResponse = await apiRequest("/api/itinerary/generate", {
                method: "POST",
                body: JSON.stringify({
                    origin,
                    destination,
                    budget,
                    days,
                    travelers: travelersCount,
                    dates: formattedDates
                })
            });
            const generatedPlan = genResponse.plan;
            const resolvedDest = generatedPlan.destination || destination;

            // Sync destination across other tools
            prefillDestinationAcrossTools(resolvedDest, origin, budget, days);

            // 2. Geocode & compute driving route gracefully (non-blocking if external Nominatim/OSRM is unavailable)
            let start = null;
            let end = null;
            let distanceText = "Not drivable / map preview unavailable";
            let durationText = "See transport & flight options";
            let routeGeometryCoords = null;

            try {
                start = await geocodePlace(origin);
                end = await geocodePlace(resolvedDest);
                fetchAndRenderWeather(resolvedDest, end);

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
                        } else {
                            distanceText = "Not drivable (flight/sea route)";
                            durationText = "See flight options";
                        }
                    }
                } catch (_) {
                    distanceText = "Not drivable (flight/sea route)";
                    durationText = "See flight options";
                }
            } catch (_) {
                fetchAndRenderWeather(resolvedDest);
            }

            const dayPlans = generatedPlan.dayPlans || [];
            const itineraryItems = generatedPlan.itineraryItems || dayPlans.map(dp => ({
                day: dp.day,
                summary: dp.summary,
                dailyBudget: dp.dailyBudget
            }));
            const dailyBudget = generatedPlan.dailyBudget || Math.round(budget / days);

            const itineraryHTML = dayPlans.map(dp => `
                <div class="feature-card">
                    <h3>📅 Day ${dp.day}: ${safeHTML(dp.title || `Explore ${resolvedDest}`)}</h3>
                    ${dp.zone ? `<p style="color:var(--accent); font-size:13px; margin-bottom:8px;">📍 Zone: ${safeHTML(dp.zone)}</p>` : ""}
                    <p>🌅 <strong>Morning:</strong> ${safeHTML(dp.morning)}</p>
                    <p>🍽 <strong>Afternoon:</strong> ${safeHTML(dp.afternoon)}</p>
                    <p>🌆 <strong>Evening:</strong> ${safeHTML(dp.evening)}</p>
                    ${dp.dining ? `<p>🍲 <strong>Food Suggestion:</strong> ${safeHTML(dp.dining)}</p>` : ""}
                    <p>💰 <strong>Daily budget:</strong> ₹${Number(dp.dailyBudget || dailyBudget).toLocaleString("en-IN")}${dp.estimatedDaySpend ? ` (est. local/food ~₹${Number(dp.estimatedDaySpend).toLocaleString("en-IN")})` : ""}</p>
                </div>
            `).join("");

            const baseTransportGuide = generatedPlan.transportationInfo || "";
            const routeLineText = distanceText.startsWith("Not drivable")
                ? `Route ${origin} → ${resolvedDest}: ${distanceText}.`
                : `Driving route ${origin} → ${resolvedDest}: ~${distanceText} (estimated ${durationText} via OpenStreetMap/OSRM).`;
            const transportInfoText = baseTransportGuide ? `${routeLineText} ${baseTransportGuide}` : routeLineText;

            window.currentTrip = {
                ...generatedPlan,
                source: "Trip Planner",
                title: `${days}-Day ${resolvedDest} Trip`,
                origin,
                destination: resolvedDest,
                dates: formattedDates,
                startDate: startDateInput,
                endDate: endDateInput,
                budget,
                estimatedTotal: generatedPlan.estimatedTotal || budget,
                days,
                travelers: travelersCount,
                dailyBudget,
                distance: distanceText,
                duration: durationText,
                transportationInfo: transportInfoText,
                itineraryItems,
                dayPlans
            };
            window.currentTrip.planHash = computePlanHash(window.currentTrip);

            const budgetNoteBanner = generatedPlan.budgetNote
                ? `<div class="budget-banner ${generatedPlan.estimatedTotal > budget ? "warning" : "ok"}" style="margin-bottom:16px;">
                        <strong>${safeHTML(generatedPlan.budgetTier || "Balanced")} Plan:</strong> ${safeHTML(generatedPlan.budgetNote)}
                        <span style="display:block; font-size:12px; margin-top:4px; opacity:0.85;">Approximate estimate: ~₹${Number(generatedPlan.estimatedTotal || budget).toLocaleString("en-IN")} total (${travelersCount} traveller${travelersCount > 1 ? "s" : ""}), not live booking prices.</span>
                   </div>`
                : "";

            tripResults.innerHTML = `
                <div class="budget-summary-grid">
                    <div class="stat-card">
                        <div class="stat-label">Route</div>
                        <div class="stat-value" style="font-size:18px;">${safeHTML(origin)} → ${safeHTML(resolvedDest)}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Target Budget (${travelersCount} pax)</div>
                        <div class="stat-value">₹${budget.toLocaleString("en-IN")}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Daily Budget</div>
                        <div class="stat-value">₹${dailyBudget.toLocaleString("en-IN")}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Duration • Pace</div>
                        <div class="stat-value" style="font-size:18px;">${days} Days • ${safeHTML(generatedPlan.budgetTier || "Balanced")}</div>
                    </div>
                </div>

                ${budgetNoteBanner}

                <div class="inline-actions" style="justify-content:center; margin-bottom:16px;">
                    <button type="button" onclick="downloadCurrentTripPDF()">Download PDF 📄</button>
                    <button type="button" onclick="openSaveTripModal(window.currentTrip)">Save to My Trips 💾</button>
                    <button type="button" class="btn-secondary" onclick="openPlanPreviewModal(window.currentTrip)">Preview Plan 👁</button>
                    <button type="button" class="btn-secondary" onclick="checkCurrentTripTransport()">Check Transport Availability 🚆</button>
                </div>

                <div class="inline-actions" style="justify-content:center; margin-bottom:20px;">
                    <button type="button" class="btn-secondary btn-small" onclick="showPage('budget')">Optimize Budget 💰</button>
                    <button type="button" class="btn-secondary btn-small" onclick="showPage('packing')">Packing List 🎒</button>
                    <button type="button" class="btn-secondary btn-small" onclick="showPage('nearby')">Nearby Places 📍</button>
                    <button type="button" class="btn-secondary btn-small" onclick="showPage('weather')">Weather 🌤</button>
                    <button type="button" class="btn-secondary btn-small" onclick="showPage('route')">Route Map 🗺️</button>
                    <button type="button" class="btn-secondary btn-small" onclick="showPage('booking')">Flights &amp; Hotels ✈️</button>
                </div>

                <div class="feature-grid">${itineraryHTML}</div>
            `;

            // Render Route Explorer content & map
            routeResults.innerHTML = `
                <div class="budget-summary-grid">
                    <div class="stat-card"><div class="stat-label">From</div><div class="stat-value" style="font-size:18px;">${safeHTML(origin)}</div></div>
                    <div class="stat-card"><div class="stat-label">To</div><div class="stat-value" style="font-size:18px;">${safeHTML(resolvedDest)}</div></div>
                    <div class="stat-card"><div class="stat-label">Distance</div><div class="stat-value" style="font-size:20px;">${safeHTML(distanceText)}</div></div>
                    <div class="stat-card"><div class="stat-label">Estimated Drive</div><div class="stat-value" style="font-size:20px;">${safeHTML(durationText)}</div></div>
                </div>
                <p style="text-align:center; color: var(--text-muted); margin-top: 8px;">Route data: OpenStreetMap / OSRM</p>
            `;

            if (typeof L !== "undefined" && start && end) {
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
                    .bindPopup("Destination: " + safeHTML(resolvedDest));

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

            // Booking links (Flights, Buses, Trains & Hotels)
            const mapsLink = `https://www.google.com/maps/dir/?api=1&origin=${encodeURIComponent(origin)}&destination=${encodeURIComponent(resolvedDest)}`;
            const defaultDepDate = startDateInput || addDaysYYYYMMDD(getTodayYYYYMMDD(), 1);
            const defaultRetDate = endDateInput || (days > 1 ? addDaysYYYYMMDD(defaultDepDate, days - 1) : "");
            const flightQuery = `Flights from ${origin} to ${resolvedDest} on ${defaultDepDate}` + (defaultRetDate ? ` return ${defaultRetDate}` : "");
            const flightLink = `https://www.google.com/travel/flights?q=${encodeURIComponent(flightQuery)}`;
            const hotelLink = `https://www.booking.com/searchresults.html?ss=${encodeURIComponent(resolvedDest)}`;

            bookingResults.innerHTML = `
                <div class="feature-grid">
                    <div class="feature-card" style="text-align:left;">
                        <h3>✈️ Book Flights</h3>
                        <p>Search flights from ${safeHTML(origin)} to ${safeHTML(resolvedDest)}.</p>
                        <label for="flightFrom">From City / Airport</label>
                        <input id="flightFrom" value="${safeHTML(origin)}" placeholder="e.g. Bengaluru or BLR">
                        <label for="flightTo">To City / Airport</label>
                        <input id="flightTo" value="${safeHTML(resolvedDest)}" placeholder="e.g. Delhi or DEL">
                        <label for="flightDate">Departure Date</label>
                        <input type="date" id="flightDate" value="${safeHTML(defaultDepDate)}">
                        <label for="flightReturnDate">Return Date <span class="label-hint">(Optional)</span></label>
                        <input type="date" id="flightReturnDate" value="${safeHTML(defaultRetDate)}">
                        <label for="flightPassengers">Passengers</label>
                        <input type="number" id="flightPassengers" min="1" max="20" value="${travelersCount}">
                        <div class="inline-actions" style="margin-top:8px;">
                            <button type="button" onclick="searchFlights()">Search Flights ✈️</button>
                            <a href="${flightLink}" target="_blank" rel="noopener" class="place-link">Google Flights →</a>
                        </div>
                    </div>

                    <div class="feature-card" style="text-align:left;">
                        <h3>🚌 Book Bus Tickets</h3>
                        <p>Search intercity AC, Sleeper, and Volvo buses from ${safeHTML(origin)} to ${safeHTML(resolvedDest)}.</p>
                        <label for="busFrom">From City</label>
                        <input id="busFrom" value="${safeHTML(origin)}" placeholder="e.g. Bengaluru">
                        <label for="busTo">To City</label>
                        <input id="busTo" value="${safeHTML(resolvedDest)}" placeholder="e.g. Goa">
                        <label for="busDate">Journey Date</label>
                        <input type="date" id="busDate" value="${safeHTML(defaultDepDate)}">
                        <div class="inline-actions" style="margin-top:8px;">
                            <button type="button" onclick="searchBuses()">Search Buses 🚌</button>
                            <a href="https://www.redbus.in/" target="_blank" rel="noopener" class="place-link">Open redBus →</a>
                        </div>
                    </div>

                    <div class="feature-card" style="text-align:left;">
                        <h3>🚆 Book Train Tickets</h3>
                        <p>Search Indian Railways trains and reserve seats on IRCTC.</p>
                        <label for="trainFrom">From Station / City</label>
                        <input id="trainFrom" value="${safeHTML(origin)}" placeholder="Enter starting station">
                        <label for="trainTo">To Station / City</label>
                        <input id="trainTo" value="${safeHTML(resolvedDest)}" placeholder="Enter destination station">
                        <label for="trainDate">Journey Date</label>
                        <input type="date" id="trainDate" value="${safeHTML(defaultDepDate)}">
                        <button type="button" onclick="searchTrains()">Search Trains 🚆</button>
                    </div>

                    <div class="feature-card" style="text-align:left;">
                        <h3>🏨 Book Hotels</h3>
                        <p>Find hotels and stays in ${safeHTML(resolvedDest)}.</p>
                        <label for="hotelCity">Destination City</label>
                        <input id="hotelCity" value="${safeHTML(resolvedDest)}" placeholder="e.g. Goa">
                        <label for="hotelCheckIn">Check-in Date <span class="label-hint">(Optional)</span></label>
                        <input type="date" id="hotelCheckIn" value="${safeHTML(defaultDepDate)}">
                        <label for="hotelCheckOut">Check-out Date <span class="label-hint">(Optional)</span></label>
                        <input type="date" id="hotelCheckOut" value="${safeHTML(defaultRetDate)}">
                        <div class="inline-actions" style="margin-top:8px;">
                            <button type="button" onclick="searchHotels()">Search Hotels 🏨</button>
                            <a href="${hotelLink}" target="_blank" rel="noopener" class="place-link">Booking.com →</a>
                        </div>
                    </div>
                </div>
                <div id="flightMessage"></div>
                <div id="busMessage"></div>
                <div id="trainMessage"></div>
                <div id="hotelMessage"></div>
                <p style="text-align:center; margin-top: 20px;">
                    <a href="${mapsLink}" target="_blank" rel="noopener">Open Driving Route in Google Maps →</a>
                </p>
            `;

            showToast(`Trip to ${resolvedDest} generated!`);
        } catch (error) {
            tripResults.innerHTML = `
                <div class="budget-banner warning">
                    <strong>Unable to plan your trip:</strong> ${safeHTML(error.message)}
                </div>
                <p style="text-align:center; color:var(--text-muted);">Please check your destination, budget, and duration, then try again.</p>
            `;
            routeResults.innerHTML = `<p class="empty-state">Plan a valid trip to preview your interactive route map.</p>`;
            bookingResults.innerHTML = `<p class="empty-state">Generate a valid trip in the Trip Planner to see personalized booking links.</p>`;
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
            <p>Continue to the official Indian Railways booking portal or check availability in WanderWise:</p>
            <div class="inline-actions" style="justify-content:center; margin-top:10px;">
                <a href="https://www.irctc.co.in/nget/train-search" target="_blank" rel="noopener" class="place-link">
                    Book Train Tickets on IRCTC →
                </a>
                <button type="button" class="btn-small btn-secondary" onclick="openBookingInTransportChecker('train', '${safeHTML(from).replace(/'/g, "\\'")}', '${safeHTML(to).replace(/'/g, "\\'")}', '${safeHTML(date)}')">
                    Check Live Availability
                </button>
            </div>
        </div>
    `;
}

function searchFlights() {
    const fromEl = document.getElementById("flightFrom");
    const toEl = document.getElementById("flightTo");
    const dateEl = document.getElementById("flightDate");
    const returnEl = document.getElementById("flightReturnDate");
    const paxEl = document.getElementById("flightPassengers");
    const message = document.getElementById("flightMessage");
    if (!fromEl || !toEl || !dateEl || !message) return;

    const from = fromEl.value.trim();
    const to = toEl.value.trim();
    const depDate = dateEl.value;
    const retDate = returnEl ? returnEl.value : "";
    const passengers = Math.max(1, Math.min(20, Number(paxEl?.value || 1)));

    if (!from || !to || !depDate) {
        showToast("Please enter origin, destination, and departure date for flights.");
        return;
    }
    if (from.toLowerCase() === to.toLowerCase()) {
        showToast("Origin and destination cannot be the same.");
        return;
    }

    const todayStr = getTodayYYYYMMDD();
    if (depDate < todayStr) {
        showToast("Flight departure date cannot be in the past.");
        return;
    }
    if (retDate && retDate < depDate) {
        showToast("Return date cannot be earlier than departure date.");
        return;
    }

    const queryText = `Flights from ${from} to ${to} on ${depDate}` + (retDate ? ` return ${retDate}` : "");
    const googleFlightsUrl = `https://www.google.com/travel/flights?q=${encodeURIComponent(queryText)}`;
    const skyscannerUrl = `https://www.skyscanner.co.in/`;

    message.innerHTML = `
        <div class="weather-card">
            <h3>✈️ Ready to book your flight!</h3>
            <p>Route: ${safeHTML(from)} → ${safeHTML(to)} (${passengers} passenger${passengers > 1 ? "s" : ""})</p>
            <p>Departure: ${safeHTML(depDate)}${retDate ? ` • Return: ${safeHTML(retDate)}` : " (One-Way)"}</p>
            <div class="inline-actions" style="justify-content:center; margin-top:10px;">
                <a href="${googleFlightsUrl}" target="_blank" rel="noopener" class="place-link">Book on Google Flights →</a>
                <a href="${skyscannerUrl}" target="_blank" rel="noopener" class="place-link">Compare on Skyscanner →</a>
                <button type="button" class="btn-small btn-secondary" onclick="openBookingInTransportChecker('flight', '${safeHTML(from).replace(/'/g, "\\'")}', '${safeHTML(to).replace(/'/g, "\\'")}', '${safeHTML(depDate)}', '${safeHTML(retDate)}', ${passengers})">
                    Check Live Availability
                </button>
            </div>
        </div>
    `;
}

function searchBuses() {
    const fromEl = document.getElementById("busFrom");
    const toEl = document.getElementById("busTo");
    const dateEl = document.getElementById("busDate");
    const message = document.getElementById("busMessage");
    if (!fromEl || !toEl || !dateEl || !message) return;

    const from = fromEl.value.trim();
    const to = toEl.value.trim();
    const date = dateEl.value;

    if (!from || !to || !date) {
        showToast("Please enter origin city, destination city, and journey date for buses.");
        return;
    }
    if (from.toLowerCase() === to.toLowerCase()) {
        showToast("Origin and destination cannot be the same.");
        return;
    }

    const todayStr = getTodayYYYYMMDD();
    if (date < todayStr) {
        showToast("Bus journey date cannot be in the past.");
        return;
    }

    message.innerHTML = `
        <div class="weather-card">
            <h3>🚌 Ready to book your bus!</h3>
            <p>From: ${safeHTML(from)} → To: ${safeHTML(to)}</p>
            <p>Journey Date: ${safeHTML(date)}</p>
            <p>Continue to an authorized intercity bus booking portal or check availability in WanderWise:</p>
            <div class="inline-actions" style="justify-content:center; margin-top:10px;">
                <a href="https://www.redbus.in/" target="_blank" rel="noopener" class="place-link">Book Bus Tickets on redBus →</a>
                <a href="https://www.abhibus.com/" target="_blank" rel="noopener" class="place-link">Compare on AbhiBus →</a>
                <button type="button" class="btn-small btn-secondary" onclick="openBookingInTransportChecker('bus', '${safeHTML(from).replace(/'/g, "\\'")}', '${safeHTML(to).replace(/'/g, "\\'")}', '${safeHTML(date)}')">
                    Check Live Availability
                </button>
            </div>
        </div>
    `;
}

function searchHotels() {
    const cityEl = document.getElementById("hotelCity");
    const inEl = document.getElementById("hotelCheckIn");
    const outEl = document.getElementById("hotelCheckOut");
    const message = document.getElementById("hotelMessage");
    if (!cityEl || !message) return;

    const city = cityEl.value.trim();
    const checkIn = inEl ? inEl.value : "";
    const checkOut = outEl ? outEl.value : "";

    if (!city) {
        showToast("Please enter a destination city to search hotels.");
        return;
    }
    const todayStr = getTodayYYYYMMDD();
    if (checkIn && checkIn < todayStr) {
        showToast("Check-in date cannot be in the past.");
        return;
    }
    if (checkIn && checkOut && checkOut < checkIn) {
        showToast("Check-out date cannot be earlier than check-in date.");
        return;
    }

    let bookingUrl = `https://www.booking.com/searchresults.html?ss=${encodeURIComponent(city)}`;
    if (checkIn) bookingUrl += `&checkin=${encodeURIComponent(checkIn)}`;
    if (checkOut) bookingUrl += `&checkout=${encodeURIComponent(checkOut)}`;

    message.innerHTML = `
        <div class="weather-card">
            <h3>🏨 Ready to book your stay in ${safeHTML(city)}!</h3>
            ${checkIn ? `<p>Check-in: ${safeHTML(checkIn)}${checkOut ? ` • Check-out: ${safeHTML(checkOut)}` : ""}</p>` : ""}
            <a href="${bookingUrl}" target="_blank" rel="noopener" class="place-link">Find Hotels on Booking.com →</a>
        </div>
    `;
}

function openBookingInTransportChecker(mode, origin, destination, depDate, retDate = "", passengers = 1) {
    if (transportOriginInput) transportOriginInput.value = origin;
    if (transportDestinationInput) transportDestinationInput.value = destination;
    if (transportDepartureInput && depDate) transportDepartureInput.value = depDate;
    if (transportTripTypeSelect) transportTripTypeSelect.value = retDate ? "round_trip" : "one_way";
    syncTransportTripTypeUI();
    if (transportReturnInput && retDate) transportReturnInput.value = retDate;
    if (transportPassengersInput) transportPassengersInput.value = String(passengers || 1);
    if (transportModeSelect) transportModeSelect.value = mode || "all";
    showPage("transport");
    runTransportAvailabilitySearch();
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

const generatedChatPlans = new Map();
let chatPlanSeq = 0;

function appendChatBubble(role, text, isTyping = false, planObj = null, metaInfo = null) {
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
        const isAI = Boolean(metaInfo && metaInfo.ai_powered);
        const aiModel = metaInfo && metaInfo.model ? metaInfo.model : "OpenAI-Compatible";
        const label = role === "user"
            ? "You"
            : (isAI ? `WanderWise AI (${safeHTML(aiModel)})` : "WanderWise Assistant (Rule-Based)");
        let actionsHTML = "";
        if (role === "assistant" && planObj && Array.isArray(planObj.dayPlans) && planObj.dayPlans.length) {
            chatPlanSeq += 1;
            const planKey = `chatplan_${chatPlanSeq}`;
            const normalized = normalizePlanObject({ ...planObj, source: isAI ? "Chatbot (AI)" : "Chatbot" });
            generatedChatPlans.set(planKey, normalized);
            actionsHTML = `
                <div class="chat-plan-actions">
                    <button type="button" class="btn-small" onclick="downloadChatPlanPDF('${planKey}')">Download PDF 📄</button>
                    <button type="button" class="btn-small btn-secondary" onclick="saveChatPlan('${planKey}')">Save to My Trips 💾</button>
                    <button type="button" class="btn-small btn-secondary-action" onclick="previewChatPlan('${planKey}')">Preview Plan 👁</button>
                </div>
            `;
        }
        const fallbackHTML = (role === "assistant" && metaInfo && metaInfo.fallback_notice)
            ? `<p style="font-size:12px; color:#ffbe76; margin-top:8px;">⚠️ ${safeHTML(metaInfo.fallback_notice)}</p>`
            : "";
        bubble.innerHTML = `<span class="chat-meta">${label}</span>${formatAssistantMarkdown(text)}${fallbackHTML}${actionsHTML}`;
    }
    chatMessagesEl.appendChild(bubble);
    chatMessagesEl.scrollTop = chatMessagesEl.scrollHeight;
    return bubble;
}

function downloadChatPlanPDF(planKey) {
    const plan = generatedChatPlans.get(planKey);
    if (!plan) {
        showToast("Unable to find that chatbot itinerary.");
        return;
    }
    downloadPlanAsPDF(plan);
}

function saveChatPlan(planKey) {
    const plan = generatedChatPlans.get(planKey);
    if (!plan) {
        showToast("Unable to find that chatbot itinerary.");
        return;
    }
    openSaveTripModal(plan);
}

function previewChatPlan(planKey) {
    const plan = generatedChatPlans.get(planKey);
    if (!plan) {
        showToast("Unable to find that chatbot itinerary.");
        return;
    }
    openPlanPreviewModal(plan, { showSaveButton: true });
}

function renderAssistantWelcome() {
    if (!chatMessagesEl) return;
    chatMessagesEl.innerHTML = "";
    assistantHistory = [];
    generatedChatPlans.clear();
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
    const orbEl = document.getElementById("lottieAssistantOrb");
    if (orbEl) orbEl.classList.add("is-thinking");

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
        appendChatBubble("assistant", data.reply, false, data.plan || null, {
            ai_powered: Boolean(data.ai_powered),
            model: data.model || null,
            fallback_notice: data.fallback_notice || ""
        });
        const pillEl = document.getElementById("assistantEnginePill");
        if (pillEl) {
            pillEl.textContent = data.ai_powered
                ? `AI Connected • ${data.model || "OpenAI-Compatible"}`
                : "Rule-Based Engine • AI-Ready";
        }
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
        const orbEl = document.getElementById("lottieAssistantOrb");
        if (orbEl) orbEl.classList.remove("is-thinking");
        if (sendBtn) {
            sendBtn.disabled = false;
            sendBtn.textContent = "Send ➤";
        }
        if (assistantInput) assistantInput.focus();
    }
}

if (assistantForm) {
    renderAssistantWelcome();
    apiRequest("/api/health")
        .then(health => {
            const pillEl = document.getElementById("assistantEnginePill");
            if (pillEl && health) {
                pillEl.textContent = health.ai_configured
                    ? `AI Connected • ${health.ai_model || "OpenAI-Compatible"}`
                    : "Rule-Based Engine • AI-Ready (.env)";
            }
        })
        .catch(() => {});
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
// 6. MY TRAVEL HISTORY, SAVED TRIPS, PDF EXPORT & PREVIEW
// =====================================================

function computePlanHash(plan) {
    const daySig = (plan.dayPlans || [])
        .map(d => `${d.day}:${d.title || ""}:${d.summary || d.morning || ""}`)
        .join("|");
    return [
        (plan.source || "Trip Planner").toLowerCase(),
        (plan.origin || "").trim().toLowerCase(),
        (plan.destination || "").trim().toLowerCase(),
        Number(plan.days || 1),
        Number(plan.budget || 0),
        Number(plan.travelers || 1),
        daySig.slice(0, 220)
    ].join("::");
}

function getMatchingPackingChecklist(destination) {
    try {
        if (packingState && packingState.destination && destination) {
            const pDest = packingState.destination.trim().toLowerCase();
            const tDest = destination.trim().toLowerCase();
            if (pDest === tDest || pDest.includes(tDest) || tDest.includes(pDest)) {
                return packingState.categories || [];
            }
        }
    } catch (_) {
        // Ignore storage read errors
    }
    return [];
}

function normalizePlanObject(rawPlan) {
    const days = Math.max(1, Number(rawPlan.days || (rawPlan.dayPlans || []).length || 1));
    const destination = String(rawPlan.destination || "").trim();
    const rawDayPlans = Array.isArray(rawPlan.dayPlans) && rawPlan.dayPlans.length
        ? rawPlan.dayPlans
        : (Array.isArray(rawPlan.itineraryItems) && rawPlan.itineraryItems.length
            ? rawPlan.itineraryItems.map(item => ({
                day: item.day,
                title: `Day ${item.day}`,
                morning: item.morning || item.summary || "",
                afternoon: item.afternoon || "",
                evening: item.evening || "",
                summary: item.summary || "",
                dailyBudget: item.dailyBudget || 0
            }))
            : Array.from({ length: days }, (_, idx) => ({
                day: idx + 1,
                title: `Day ${idx + 1} in ${destination || "Destination"}`,
                morning: `Explore ${destination || "your destination"}`,
                afternoon: "",
                evening: "",
                summary: `${days}-day trip plan for ${destination || "destination"}.`,
                dailyBudget: 0
            })));

    const normalized = {
        ...rawPlan,
        source: rawPlan.source || "Trip Planner",
        title: (rawPlan.title || `${days}-Day ${destination || "Travel"} Trip`).trim(),
        origin: (rawPlan.origin || "").trim(),
        destination,
        dates: (rawPlan.dates || "Flexible Dates").trim(),
        days,
        travelers: Math.max(1, Number(rawPlan.travelers || 1)),
        budget: Number(rawPlan.budget || 0),
        estimatedTotal: Number(rawPlan.estimatedTotal || rawPlan.budget || 0),
        dayPlans: rawDayPlans,
        itineraryItems: rawDayPlans.map(d => ({
            day: d.day,
            summary: d.summary || d.morning || d.title,
            dailyBudget: d.dailyBudget || 0
        })),
        attractions: Array.isArray(rawPlan.attractions) ? rawPlan.attractions : [],
        foodSuggestions: Array.isArray(rawPlan.foodSuggestions) ? rawPlan.foodSuggestions : [],
        costBreakdown: Array.isArray(rawPlan.costBreakdown) ? rawPlan.costBreakdown : [],
        transportationInfo: rawPlan.transportationInfo || "",
        accommodationInfo: rawPlan.accommodationInfo || "",
        travelTips: Array.isArray(rawPlan.travelTips) ? rawPlan.travelTips : [],
        notes: rawPlan.notes || "",
        diaryEntries: Array.isArray(rawPlan.diaryEntries) ? rawPlan.diaryEntries : [],
        packingChecklist: (Array.isArray(rawPlan.packingChecklist) && rawPlan.packingChecklist.length)
            ? rawPlan.packingChecklist
            : getMatchingPackingChecklist(destination)
    };
    if (!normalized.planHash) {
        normalized.planHash = computePlanHash(normalized);
    }
    return normalized;
}

async function downloadPlanAsPDF(planObj) {
    if (!planObj || (!planObj.destination && !(planObj.dayPlans || []).length)) {
        showToast("Please generate or select a travel plan before downloading PDF.");
        return;
    }

    const payload = normalizePlanObject(planObj);
    showToast(`Generating PDF for ${payload.destination || "your trip"}...`);

    try {
        const response = await fetch(`${API_BASE_URL}/api/export-pdf`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });

        if (!response.ok) {
            let errMsg = `PDF export failed (HTTP ${response.status}).`;
            try {
                const errJson = await response.json();
                if (errJson.error) errMsg = errJson.error;
            } catch (_) {
                // Keep default message
            }
            throw new Error(errMsg);
        }

        const blob = await response.blob();
        if (!blob || blob.size < 200) {
            throw new Error("Generated PDF was empty.");
        }

        const disposition = response.headers.get("Content-Disposition") || "";
        const match = disposition.match(/filename="?([^"]+)"?/i);
        const safeDest = (payload.destination || "Trip").replace(/[^a-zA-Z0-9]+/g, "_").replace(/^_|_$/g, "") || "Trip";
        const filename = match ? match[1] : `WanderWise_${safeDest}_${payload.days}_Day_Trip.pdf`;

        const blobUrl = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = blobUrl;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(blobUrl), 2500);
        showToast(`Downloaded ${filename}`);
    } catch (err) {
        const msg = err.message && err.message.includes("Failed to fetch")
            ? `Cannot connect to Flask backend at ${API_BASE_URL} for PDF export.`
            : err.message;
        showToast(msg || "Unable to export PDF right now.");
    }
}

function downloadCurrentTripPDF() {
    if (!window.currentTrip) {
        showToast("Generate a trip first to download its PDF.");
        return;
    }
    downloadPlanAsPDF(window.currentTrip);
}

// =====================================================
// PREVIEW PLAN MODAL
// =====================================================

const planPreviewModal = document.getElementById("planPreviewModal");
const previewModalTitle = document.getElementById("previewModalTitle");
const previewModalSubtitle = document.getElementById("previewModalSubtitle");
const planPreviewBody = document.getElementById("planPreviewBody");
const previewModalActions = document.getElementById("previewModalActions");
const closePreviewModalBtn = document.getElementById("closePreviewModalBtn");
let activePreviewPlan = null;

function openPlanPreviewModal(planObj, { showSaveButton = true } = {}) {
    if (!planPreviewModal || !planObj) return;
    const plan = normalizePlanObject(planObj);
    activePreviewPlan = plan;

    if (previewModalTitle) previewModalTitle.textContent = plan.title;
    if (previewModalSubtitle) {
        const route = plan.origin ? `${plan.origin} → ${plan.destination}` : plan.destination;
        previewModalSubtitle.textContent = `${route} • ${plan.days} Day(s) • ${plan.travelers} Traveller(s) • ${plan.dates} • Source: ${plan.source}`;
    }

    const daysHTML = (plan.dayPlans || []).map(dp => `
        <div class="preview-day-card">
            <h4>Day ${dp.day}${dp.title ? `: ${safeHTML(dp.title)}` : ""} ${dp.dailyBudget ? `• ~₹${Number(dp.dailyBudget).toLocaleString("en-IN")}/day` : ""}</h4>
            ${dp.morning ? `<p>🌅 <strong>Morning:</strong> ${safeHTML(dp.morning)}</p>` : ""}
            ${dp.afternoon ? `<p>🍽 <strong>Afternoon:</strong> ${safeHTML(dp.afternoon)}</p>` : ""}
            ${dp.evening ? `<p>🌆 <strong>Evening:</strong> ${safeHTML(dp.evening)}</p>` : ""}
            ${(!dp.morning && !dp.afternoon && !dp.evening && dp.summary) ? `<p>${safeHTML(dp.summary)}</p>` : ""}
        </div>
    `).join("");

    const costHTML = (plan.costBreakdown && plan.costBreakdown.length)
        ? `
            <div class="preview-day-card">
                <h4>💰 Approximate Cost Breakdown (INR)</h4>
                ${plan.costBreakdown.map(c => `<p>• ${safeHTML(c.label)}: ~₹${Number(c.amount || 0).toLocaleString("en-IN")}</p>`).join("")}
                ${plan.estimatedTotal ? `<p style="margin-top:6px;"><strong>Total Estimated: ~₹${Number(plan.estimatedTotal).toLocaleString("en-IN")}</strong></p>` : ""}
            </div>
        `
        : "";

    const extrasHTML = `
        ${(plan.attractions && plan.attractions.length) ? `<div class="preview-day-card"><h4>📍 Highlighted Attractions</h4><p>${plan.attractions.map(safeHTML).join(", ")}</p></div>` : ""}
        ${(plan.foodSuggestions && plan.foodSuggestions.length) ? `<div class="preview-day-card"><h4>🍽 Food Suggestions</h4><p>${plan.foodSuggestions.map(safeHTML).join(", ")}</p></div>` : ""}
        ${(plan.transportationInfo || plan.accommodationInfo) ? `
            <div class="preview-day-card">
                <h4>🚆 Transport &amp; Accommodation</h4>
                ${plan.transportationInfo ? `<p>${safeHTML(plan.transportationInfo)}</p>` : ""}
                ${plan.accommodationInfo ? `<p>${safeHTML(plan.accommodationInfo)}</p>` : ""}
            </div>
        ` : ""}
        ${(plan.travelTips && plan.travelTips.length) ? `
            <div class="preview-day-card">
                <h4>💡 Travel Tips</h4>
                ${plan.travelTips.map(t => `<p>• ${safeHTML(t)}</p>`).join("")}
            </div>
        ` : ""}
        ${plan.notes ? `<div class="preview-day-card"><h4>📝 Personal Notes</h4><p>${safeHTML(plan.notes)}</p></div>` : ""}
        ${(plan.packingChecklist && plan.packingChecklist.length) ? `
            <div class="preview-day-card">
                <h4>🎒 Attached Packing Checklist (${plan.destination})</h4>
                ${plan.packingChecklist.map(cat => `<p><strong>${safeHTML(cat.name || cat.category)}:</strong> ${(cat.items || []).map(i => safeHTML(typeof i === "string" ? i : i.text)).join(", ")}</p>`).join("")}
            </div>
        ` : ""}
        <div class="disclaimer-box" style="margin-top:4px;">
            ℹ️ <strong>Offline vs Online Note:</strong> Downloaded PDFs and saved trips work 100% offline. Live weather, interactive maps, and booking links require internet access.
        </div>
    `;

    if (planPreviewBody) {
        planPreviewBody.innerHTML = `${daysHTML}${costHTML}${extrasHTML}`;
    }

    if (previewModalActions) {
        const saveBtn = showSaveButton
            ? `<button type="button" class="btn-small btn-secondary" onclick="openSaveTripModal(activePreviewPlan)">Save to My Trips 💾</button>`
            : "";
        previewModalActions.innerHTML = `
            <button type="button" class="btn-small" onclick="downloadPlanAsPDF(activePreviewPlan)">Download PDF 📄</button>
            ${saveBtn}
            <button type="button" class="btn-small btn-secondary-action" onclick="closePlanPreviewModal()">Close</button>
        `;
    }

    planPreviewModal.classList.remove("hidden");
}

function closePlanPreviewModal() {
    if (planPreviewModal) planPreviewModal.classList.add("hidden");
}

if (closePreviewModalBtn) {
    closePreviewModalBtn.addEventListener("click", closePlanPreviewModal);
}

// =====================================================
// UNIFIED STORAGE SERVICE (LOCALSTORAGE + DB-READY)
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

    findByHash(planHash) {
        if (!planHash) return null;
        return this.getAll().find(t => t.planHash === planHash) || null;
    },

    create(tripData) {
        const trips = this.getAll();
        const nowIso = new Date().toISOString();
        const normalized = normalizePlanObject(tripData);
        const record = {
            ...normalized,
            id: "trip_" + Date.now() + "_" + Math.random().toString(36).slice(2, 6),
            createdAt: nowIso,
            updatedAt: nowIso,
            rating: Number(tripData.rating || 0),
            notes: tripData.notes || "",
            diaryEntries: Array.isArray(tripData.diaryEntries) ? tripData.diaryEntries : []
        };
        trips.unshift(record);
        this._saveAll(trips);
        return record;
    },

    update(tripId, patch) {
        const trips = this.getAll();
        const idx = trips.findIndex(t => t.id === tripId);
        if (idx === -1) return null;
        trips[idx] = {
            ...trips[idx],
            ...patch,
            updatedAt: new Date().toISOString()
        };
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
        trip.updatedAt = new Date().toISOString();
        this._saveAll(trips);
        return trip;
    }
};

let pendingDeleteTripId = null;
let pendingSavePlan = null;

function formatSavedDate(isoString) {
    if (!isoString) return "Recently";
    try {
        return new Date(isoString).toLocaleDateString("en-IN", {
            day: "numeric",
            month: "short",
            year: "numeric"
        });
    } catch (_) {
        return "Recently";
    }
}

function getFilteredSortedSavedTrips() {
    const searchEl = document.getElementById("savedSearchInput");
    const sortEl = document.getElementById("savedSortSelect");
    const query = (searchEl ? searchEl.value : "").trim().toLowerCase();
    const sortMode = sortEl ? sortEl.value : "newest";

    let trips = TripStorageService.getAll();
    if (query) {
        trips = trips.filter(t =>
            (t.destination || "").toLowerCase().includes(query) ||
            (t.title || "").toLowerCase().includes(query) ||
            (t.origin || "").toLowerCase().includes(query)
        );
    }

    if (sortMode === "oldest") {
        trips.sort((a, b) => new Date(a.createdAt || 0) - new Date(b.createdAt || 0));
    } else if (sortMode === "dest_az") {
        trips.sort((a, b) => (a.destination || "").localeCompare(b.destination || ""));
    } else {
        trips.sort((a, b) => new Date(b.createdAt || 0) - new Date(a.createdAt || 0));
    }
    return trips;
}

function renderSavedTrips() {
    const container = document.getElementById("savedTripsList");
    const badge = document.getElementById("savedCountBadge");
    if (!container) return;

    const allTrips = TripStorageService.getAll();
    if (badge) {
        badge.textContent = `${allTrips.length} Saved Trip${allTrips.length === 1 ? "" : "s"}`;
    }

    if (!allTrips.length) {
        container.innerHTML = `<p class="empty-state">You haven't saved any trips yet. Generate a travel plan and save it here!</p>`;
        return;
    }

    const trips = getFilteredSortedSavedTrips();
    if (!trips.length) {
        container.innerHTML = `<p class="empty-state">No saved trips match your search.</p>`;
        return;
    }

    container.innerHTML = `<div class="saved-trips-grid">${trips.map(trip => {
        const stars = [1, 2, 3, 4, 5].map(num => `
            <button type="button" class="star-btn ${num <= (trip.rating || 0) ? "filled" : ""}"
                    onclick="setTripRating('${safeHTML(trip.id)}', ${num})"
                    aria-label="Rate ${num} stars">★</button>
        `).join("");

        const dayList = (trip.dayPlans && trip.dayPlans.length)
            ? trip.dayPlans
            : (trip.itineraryItems || []);

        const itineraryHTML = dayList.length
            ? dayList.map(item => `<div><strong>Day ${item.day}:</strong> ${safeHTML(item.summary || item.morning || item.title || "")}</div>`).join("")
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
            : `<button type="button" class="btn-small btn-danger" onclick="requestDeleteTrip('${safeHTML(trip.id)}')">Delete Plan</button>`;

        const sourceLabel = trip.source || "Trip Planner";
        const budgetDisplay = Number(trip.estimatedTotal || trip.budget || 0).toLocaleString("en-IN");

        return `
            <article class="saved-trip-card">
                <div class="saved-trip-header">
                    <div>
                        <span class="source-badge">${safeHTML(sourceLabel)}</span>
                        <h3 style="margin-top:6px;">${safeHTML(trip.title)}</h3>
                        <p style="font-size:13.5px; color:var(--text-muted);">
                            📍 ${trip.origin ? safeHTML(trip.origin) + " → " : ""}${safeHTML(trip.destination)}
                        </p>
                    </div>
                    <div class="star-rating" title="Rate this trip">${stars}</div>
                </div>

                <div class="dest-metrics">
                    <span>📅 ${safeHTML(trip.dates || "Flexible Dates")}</span>
                    <span>🕒 ${trip.days || 1} day(s)</span>
                    <span>👥 ${trip.travelers || 1} traveller(s)</span>
                    <span>💰 ₹${budgetDisplay}</span>
                </div>
                <div style="font-size:12px; color:var(--text-muted);">
                    Saved: ${formatSavedDate(trip.createdAt)}${trip.updatedAt && trip.updatedAt !== trip.createdAt ? ` • Updated: ${formatSavedDate(trip.updatedAt)}` : ""}
                </div>

                <div class="itinerary-preview-box">${itineraryHTML}</div>

                <div class="inline-actions" style="margin-top:4px;">
                    <button type="button" class="btn-small" onclick="viewSavedTrip('${safeHTML(trip.id)}')">View Full Plan 👁</button>
                    <button type="button" class="btn-small btn-secondary" onclick="downloadSavedTripPDF('${safeHTML(trip.id)}')">Download PDF 📄</button>
                    <button type="button" class="btn-small btn-secondary" onclick="checkSavedTripTransport('${safeHTML(trip.id)}')">Check Transport 🚆</button>
                    <button type="button" class="btn-small btn-secondary-action" onclick="openEditTripModal('${safeHTML(trip.id)}')">Edit Plan ✏️</button>
                    ${deleteControls}
                </div>

                <div>
                    <label for="notes_${safeHTML(trip.id)}" style="margin-top:6px;">Personal Notes</label>
                    <textarea id="notes_${safeHTML(trip.id)}" rows="2" placeholder="Add trip notes...">${safeHTML(trip.notes || "")}</textarea>
                    <div class="inline-actions" style="margin-top:8px;">
                        <button type="button" class="btn-small" onclick="saveTripNotes('${safeHTML(trip.id)}')">Save Notes</button>
                        <button type="button" class="btn-small btn-secondary-action"
                                onclick="useDestinationInPlanner('${safeHTML(trip.destination)}', ${Number(trip.budget || 15000)}, ${Number(trip.days || 4)})">
                            Open in Planner
                        </button>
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

function viewSavedTrip(tripId) {
    const trip = TripStorageService.getAll().find(t => t.id === tripId);
    if (!trip) return;
    openPlanPreviewModal(trip, { showSaveButton: false });
}

function downloadSavedTripPDF(tripId) {
    const trip = TripStorageService.getAll().find(t => t.id === tripId);
    if (!trip) {
        showToast("Saved trip not found.");
        return;
    }
    downloadPlanAsPDF(trip);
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
    renderSavedTrips();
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

// =====================================================
// EDIT SAVED TRIP MODAL
// =====================================================

const editTripModal = document.getElementById("editTripModal");
const editTripModalForm = document.getElementById("editTripModalForm");
const closeEditModalBtn = document.getElementById("closeEditModalBtn");
const cancelEditModalBtn = document.getElementById("cancelEditModalBtn");

function openEditTripModal(tripId) {
    const trip = TripStorageService.getAll().find(t => t.id === tripId);
    if (!trip || !editTripModal) return;

    document.getElementById("editTripId").value = trip.id;
    document.getElementById("editTripTitle").value = trip.title || "";
    document.getElementById("editTripOrigin").value = trip.origin || "";
    document.getElementById("editTripDestination").value = trip.destination || "";
    document.getElementById("editTripDates").value = trip.dates || "Flexible Dates";
    document.getElementById("editTripDays").value = trip.days || 1;
    document.getElementById("editTripTravelers").value = trip.travelers || 1;
    document.getElementById("editTripBudget").value = trip.budget || 0;
    document.getElementById("editTripNotes").value = trip.notes || "";

    const daysContainer = document.getElementById("editTripDaysContainer");
    const dayPlans = (trip.dayPlans && trip.dayPlans.length)
        ? trip.dayPlans
        : (trip.itineraryItems || []).map(i => ({ day: i.day, summary: i.summary }));
    if (daysContainer) {
        daysContainer.innerHTML = dayPlans.map((dp, idx) => `
            <div style="margin-bottom:8px;">
                <label for="editDaySummary_${idx}" style="margin-top:4px;">Day ${dp.day} Plan</label>
                <input id="editDaySummary_${idx}" type="text" value="${safeHTML(dp.summary || dp.morning || "")}">
            </div>
        `).join("");
    }

    editTripModal.classList.remove("hidden");
}

function closeEditTripModal() {
    if (editTripModal) editTripModal.classList.add("hidden");
}

if (closeEditModalBtn) closeEditModalBtn.addEventListener("click", closeEditTripModal);
if (cancelEditModalBtn) cancelEditModalBtn.addEventListener("click", closeEditTripModal);

if (editTripModalForm) {
    editTripModalForm.addEventListener("submit", event => {
        event.preventDefault();
        const tripId = document.getElementById("editTripId").value;
        const existing = TripStorageService.getAll().find(t => t.id === tripId);
        if (!existing) return;

        const title = document.getElementById("editTripTitle").value.trim();
        const origin = document.getElementById("editTripOrigin").value.trim();
        const destination = document.getElementById("editTripDestination").value.trim();
        const dates = document.getElementById("editTripDates").value.trim();
        const days = Math.max(1, Number(document.getElementById("editTripDays").value || 1));
        const travelers = Math.max(1, Number(document.getElementById("editTripTravelers").value || 1));
        const budget = Math.max(0, Number(document.getElementById("editTripBudget").value || 0));
        const notes = document.getElementById("editTripNotes").value.trim();

        if (!title || !destination || !dates) {
            showToast("Title, destination, and dates are required.");
            return;
        }

        const existingDays = (existing.dayPlans && existing.dayPlans.length)
            ? existing.dayPlans
            : (existing.itineraryItems || []).map(i => ({ day: i.day, summary: i.summary }));

        const updatedDayPlans = existingDays.map((dp, idx) => {
            const inputEl = document.getElementById(`editDaySummary_${idx}`);
            const newSummary = inputEl ? inputEl.value.trim() : (dp.summary || "");
            return {
                ...dp,
                summary: newSummary,
                morning: newSummary || dp.morning || ""
            };
        });

        TripStorageService.update(tripId, {
            title,
            origin,
            destination,
            dates,
            days,
            travelers,
            budget,
            estimatedTotal: existing.estimatedTotal || budget,
            notes,
            dayPlans: updatedDayPlans,
            itineraryItems: updatedDayPlans.map(d => ({ day: d.day, summary: d.summary, dailyBudget: d.dailyBudget || 0 }))
        });

        closeEditTripModal();
        renderSavedTrips();
        showToast("Saved trip updated!");
    });
}

// =====================================================
// SAVE TRIP MODAL (SHARED BY CHATBOT & TRIP PLANNER)
// =====================================================

const saveTripModal = document.getElementById("saveTripModal");
const saveTripModalForm = document.getElementById("saveTripModalForm");
const closeSaveModalBtn = document.getElementById("closeSaveModalBtn");

function openSaveTripModal(planOverride = null) {
    const targetPlan = planOverride || window.currentTrip;
    if (!targetPlan || !saveTripModal) {
        showToast("Generate a trip first before saving.");
        return;
    }
    pendingSavePlan = normalizePlanObject(targetPlan);
    document.getElementById("modalTripTitle").value = pendingSavePlan.title || `${pendingSavePlan.days}-Day ${pendingSavePlan.destination} Trip`;
    document.getElementById("modalTripDates").value = pendingSavePlan.dates || "Upcoming Trip";
    const travInput = document.getElementById("modalTripTravelers");
    if (travInput) travInput.value = pendingSavePlan.travelers || 1;
    document.getElementById("modalTripNotes").value = pendingSavePlan.notes || "";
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
        const basePlan = pendingSavePlan || window.currentTrip;
        if (!basePlan) return;

        const title = document.getElementById("modalTripTitle").value.trim();
        const dates = document.getElementById("modalTripDates").value.trim();
        const travelers = Math.max(1, Number(document.getElementById("modalTripTravelers")?.value || basePlan.travelers || 1));
        const notes = document.getElementById("modalTripNotes").value.trim();
        if (!title || !dates) return;

        const planHash = computePlanHash(basePlan);
        const duplicate = TripStorageService.findByHash(planHash);
        if (duplicate) {
            TripStorageService.update(duplicate.id, { title, dates, travelers, notes });
            saveTripModal.classList.add("hidden");
            renderSavedTrips();
            showToast("This plan was already in My Trips — updated details without duplicating!");
            return;
        }

        TripStorageService.create({
            ...basePlan,
            title,
            dates,
            travelers,
            notes,
            planHash
        });

        saveTripModal.classList.add("hidden");
        pendingSavePlan = null;
        renderSavedTrips();
        showToast("Trip saved to My Travel History!");
    });
}

// Search & Sort listeners for My Travel History
const savedSearchInput = document.getElementById("savedSearchInput");
const savedSortSelect = document.getElementById("savedSortSelect");
if (savedSearchInput) {
    savedSearchInput.addEventListener("input", () => renderSavedTrips());
}
if (savedSortSelect) {
    savedSortSelect.addEventListener("change", () => renderSavedTrips());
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

        TripStorageService.create({
            source: "Manual",
            title,
            origin,
            destination,
            dates,
            budget,
            days,
            notes
        });
        manualTripForm.reset();
        manualTripForm.classList.add("hidden");
        renderSavedTrips();
        showToast("Trip added to My Travel History!");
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
const nearbyValidationError = document.getElementById("nearbyValidationError");
const nearbyRefreshBtn = document.getElementById("nearbyRefreshBtn");
const nearbyClearBtn = document.getElementById("nearbyClearBtn");
const nearbySearchBtn = document.getElementById("nearbySearchBtn");
const nearbyRadiusSelect = document.getElementById("nearbyRadius");
const nearbyCustomRadiusWrap = document.getElementById("nearbyCustomRadiusWrap");
const nearbyCustomRadiusInput = document.getElementById("nearbyCustomRadiusKm");
const nearbyCategorySelect = document.getElementById("nearbyCategory");
const nearbyQueryInput = document.getElementById("nearbyQuery");
const clearKeywordBtn = document.getElementById("clearKeywordBtn");

const NEARBY_CACHE_TTL_MS = 5 * 60 * 1000; // 5 minutes
const NEARBY_PAGE_SIZE = 12;
const nearbyClientCache = new Map();
let activeNearbyController = null;
let isNearbySearching = false;
let activeNearbySignature = "";
let nearbyMarkersByIndex = [];
let currentNearbyPlaces = [];
let lastNearbyResponse = null;
let lastNearbyResponseKey = "";
let lastNearbyFromCache = false;
let currentNearbyPage = 1;

function normalizeSearchText(value) {
    return String(value ?? "").trim().replace(/\s+/g, " ").toLowerCase();
}

function matchesNearbyKeyword(place, normalizedQuery) {
    if (!normalizedQuery) return true;
    const haystack = [place.name, place.category, place.address, place.description]
        .map(normalizeSearchText)
        .join(" ");
    if (haystack.includes(normalizedQuery)) return true;
    const tokens = normalizedQuery.split(" ").filter(Boolean);
    return tokens.every(tok => haystack.includes(tok));
}

function getSelectedNearbyRadius() {
    if (!nearbyRadiusSelect) {
        return { meters: 5000, labelKm: 5, error: null };
    }
    if (nearbyRadiusSelect.value === "custom") {
        const raw = nearbyCustomRadiusInput ? nearbyCustomRadiusInput.value.trim() : "";
        const km = Number(raw);
        if (!raw || !Number.isFinite(km) || km < 1 || km > 50) {
            return {
                meters: null,
                labelKm: null,
                error: "Please enter a custom search radius between 1 and 50 km."
            };
        }
        return { meters: Math.round(km * 1000), labelKm: Number(km.toFixed(1)), error: null };
    }
    const meters = Number(nearbyRadiusSelect.value) || 5000;
    return { meters, labelKm: meters / 1000, error: null };
}

function syncCustomRadiusVisibility() {
    if (!nearbyRadiusSelect || !nearbyCustomRadiusWrap) return;
    const isCustom = nearbyRadiusSelect.value === "custom";
    nearbyCustomRadiusWrap.classList.toggle("hidden", !isCustom);
}

function syncClearKeywordButton() {
    if (!clearKeywordBtn || !nearbyQueryInput) return;
    const hasQuery = Boolean(nearbyQueryInput.value.trim());
    clearKeywordBtn.classList.toggle("hidden", !hasQuery);
}

function showNearbyValidationError(message) {
    if (nearbyValidationError) {
        nearbyValidationError.textContent = message;
        nearbyValidationError.classList.remove("hidden");
    }
    showToast(message);
}

function clearNearbyValidationError() {
    if (nearbyValidationError) {
        nearbyValidationError.textContent = "";
        nearbyValidationError.classList.add("hidden");
    }
}

function highlightNearbyCard(index, { scrollCard = false, focusMap = false } = {}) {
    document.querySelectorAll(".nearby-card").forEach(card => {
        card.classList.toggle("active-place", Number(card.dataset.placeIndex) === index);
    });
    if (scrollCard) {
        const card = document.querySelector(`.nearby-card[data-place-index="${index}"]`);
        if (card) {
            card.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
    }
    if (focusMap && window.nearbyMap && nearbyMarkersByIndex[index]) {
        const marker = nearbyMarkersByIndex[index];
        const latLng = marker.getLatLng();
        window.nearbyMap.setView(latLng, Math.max(window.nearbyMap.getZoom(), 15), { animate: true });
        marker.openPopup();
    }
}

function renderNearbyMapWithPlaces(center, destinationName, filteredPlaces) {
    nearbyMarkersByIndex = [];
    if (typeof L === "undefined" || !nearbyMapEl) return;

    nearbyMapEl.classList.remove("hidden");
    if (window.nearbyMap) {
        window.nearbyMap.remove();
        window.nearbyMap = null;
    }
    window.nearbyMap = L.map("nearbyMap");
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
    }).addTo(window.nearbyMap);

    const latLngs = [[center.lat, center.lon]];
    L.circleMarker([center.lat, center.lon], {
        radius: 9,
        color: "#ffffff",
        fillColor: "#ff5e7e",
        fillOpacity: 0.95
    }).addTo(window.nearbyMap).bindPopup(`<strong>Center: ${safeHTML(destinationName)}</strong>`);

    filteredPlaces.forEach((place, idx) => {
        latLngs.push([place.lat, place.lon]);
        const addrLine = place.address ? `<br>${safeHTML(place.address)}` : "";
        const marker = L.marker([place.lat, place.lon])
            .addTo(window.nearbyMap)
            .bindPopup(
                `<strong>${safeHTML(place.name)}</strong><br>${safeHTML(place.category)} • ${place.distance_km} km${addrLine}<br><a href="${safeHTML(place.google_maps_url)}" target="_blank" rel="noopener">Directions →</a>`
            );
        marker.on("click", () => {
            const targetPage = Math.floor(idx / NEARBY_PAGE_SIZE) + 1;
            if (targetPage !== currentNearbyPage) {
                currentNearbyPage = targetPage;
                renderNearbyCardsOnly();
            }
            highlightNearbyCard(idx, { scrollCard: true, focusMap: false });
        });
        nearbyMarkersByIndex.push(marker);
    });

    if (latLngs.length > 1) {
        window.nearbyMapBounds = L.latLngBounds(latLngs);
        window.nearbyMap.fitBounds(window.nearbyMapBounds, { padding: [30, 30] });
    } else {
        window.nearbyMap.setView([center.lat, center.lon], 13);
        window.nearbyMapBounds = null;
    }
    setTimeout(() => window.nearbyMap.invalidateSize(), 200);
}

function renderNearbyCardsOnly() {
    if (!nearbyResults) return;
    if (!currentNearbyPlaces.length) {
        nearbyResults.innerHTML = "";
        return;
    }

    const totalPages = Math.max(1, Math.ceil(currentNearbyPlaces.length / NEARBY_PAGE_SIZE));
    if (currentNearbyPage > totalPages) currentNearbyPage = totalPages;
    if (currentNearbyPage < 1) currentNearbyPage = 1;

    const startIdx = (currentNearbyPage - 1) * NEARBY_PAGE_SIZE;
    const pagePlaces = currentNearbyPlaces.slice(startIdx, startIdx + NEARBY_PAGE_SIZE);

    const cardsHTML = pagePlaces.map((place, offset) => {
        const globalIdx = startIdx + offset;
        return `
            <article class="nearby-card" data-place-index="${globalIdx}" onclick="onNearbyCardClick(event, ${globalIdx})">
                <div class="saved-trip-header">
                    <h3>${safeHTML(place.name)}</h3>
                    <span class="tag-pill">${safeHTML(place.category)}</span>
                </div>
                <div class="nearby-card-meta">📏 ~${place.distance_km} km from center</div>
                ${place.address ? `<div class="nearby-card-meta">📍 ${safeHTML(place.address)}</div>` : ""}
                ${place.description ? `<p class="nearby-card-desc">${safeHTML(place.description)}</p>` : ""}
                ${place.website ? `<div class="nearby-card-meta"><a href="${safeHTML(place.website)}" target="_blank" rel="noopener">Learn more ↗</a></div>` : ""}
                <a class="btn btn-small" style="margin-top:auto;" href="${safeHTML(place.google_maps_url)}" target="_blank" rel="noopener">
                    Directions in Google Maps 🧭
                </a>
            </article>
        `;
    }).join("");

    const paginationHTML = totalPages > 1
        ? `
            <div class="pagination-row">
                <button type="button" class="btn-small btn-secondary" ${currentNearbyPage <= 1 ? "disabled" : ""}
                        onclick="changeNearbyPage(${currentNearbyPage - 1})">← Previous</button>
                <span class="info-pill">Page ${currentNearbyPage} of ${totalPages} (${currentNearbyPlaces.length} places)</span>
                <button type="button" class="btn-small btn-secondary" ${currentNearbyPage >= totalPages ? "disabled" : ""}
                        onclick="changeNearbyPage(${currentNearbyPage + 1})">Next →</button>
            </div>
        `
        : "";

    nearbyResults.innerHTML = `<div class="nearby-grid">${cardsHTML}</div>${paginationHTML}`;
}

function changeNearbyPage(nextPage) {
    currentNearbyPage = nextPage;
    renderNearbyCardsOnly();
    if (nearbyResults) {
        nearbyResults.scrollIntoView({ behavior: "smooth", block: "start" });
    }
}

function renderNearbyPlacesView(data, searchQuery = "", fromClientCache = false) {
    const allPlaces = data.places || [];
    const normalizedQuery = normalizeSearchText(searchQuery);
    const filteredPlaces = normalizedQuery
        ? allPlaces.filter(place => matchesNearbyKeyword(place, normalizedQuery))
        : allPlaces;

    currentNearbyPlaces = filteredPlaces;
    syncClearKeywordButton();

    const radiusKm = data.radius_km ?? ((data.radius || 5000) / 1000);

    if (!filteredPlaces.length) {
        renderNearbyMapWithPlaces(data.center, data.destination, []);
        if (normalizedQuery) {
            nearbyStatus.innerHTML = `
                <div class="empty-state">
                    <p><strong>No matching places found</strong> for "${safeHTML(searchQuery.trim())}" among ${allPlaces.length} attractions near ${safeHTML(data.destination)} (within ${radiusKm} km).</p>
                    <div class="inline-actions" style="justify-content:center; margin-top:12px;">
                        <button type="button" class="btn-small" onclick="clearKeywordFilter()">Clear Keyword Filter ✕</button>
                    </div>
                </div>
            `;
        } else {
            nearbyStatus.innerHTML = `<p class="empty-state">No major attractions found in this area near "${safeHTML(data.destination)}" within ${radiusKm} km. Try expanding the search radius (10–20 km) or selecting "All Attractions".</p>`;
        }
        nearbyResults.innerHTML = "";
        return;
    }

    const majorPlaces = filteredPlaces.filter(p => p.is_major);
    const otherPlaces = filteredPlaces.filter(p => !p.is_major);
    const cacheLabel = (fromClientCache || data.cached) ? " • Loaded from cache" : "";
    const filterSummary = normalizedQuery
        ? `Showing ${filteredPlaces.length} matching attraction${filteredPlaces.length === 1 ? "" : "s"} (filtered from ${allPlaces.length} within ${radiusKm} km${cacheLabel})`
        : `Found ${filteredPlaces.length} attraction${filteredPlaces.length === 1 ? "" : "s"} near ${safeHTML(data.destination)} (within ${radiusKm} km${cacheLabel})`;

    const noMajorNotice = (majorPlaces.length === 0 && otherPlaces.length > 0 && !normalizedQuery)
        ? `<div class="disclaimer-box" style="margin-top:8px; margin-bottom:10px; text-align:center;">ℹ️ No major attractions found in this area within ${radiusKm} km. Showing other verified nearby attractions below—try 10–20 km for city-wide landmarks.</div>`
        : "";
    const fallbackBanner = data.fallback_notice
        ? `<div class="disclaimer-box" style="margin-top:8px; margin-bottom:10px; text-align:center;">ℹ️ ${safeHTML(data.fallback_notice)}</div>`
        : "";
    const largeSearchBanner = data.large_search_note
        ? `<div class="disclaimer-box" style="margin-top:8px; margin-bottom:10px; text-align:center;">🔎 ${safeHTML(data.large_search_note)}</div>`
        : "";

    nearbyStatus.innerHTML = `
        <p style="text-align:center; color:var(--accent); font-weight:600;">
            ${filterSummary}
        </p>
        ${noMajorNotice}
        ${fallbackBanner}
        ${largeSearchBanner}
        <p style="text-align:center; font-size:12.5px; color:var(--text-muted);">
            ${safeHTML(data.attribution)}
        </p>
    `;

    renderNearbyMapWithPlaces(data.center, data.destination, filteredPlaces);
    renderNearbyCardsOnly();
}

function clearKeywordFilter() {
    if (nearbyQueryInput) nearbyQueryInput.value = "";
    syncClearKeywordButton();
    currentNearbyPage = 1;
    if (lastNearbyResponse) {
        renderNearbyPlacesView(lastNearbyResponse, "", lastNearbyFromCache);
    }
}

function applyKeywordFilterLocally() {
    syncClearKeywordButton();
    const dest = document.getElementById("nearbyDestination")?.value.trim() || "";
    const cat = nearbyCategorySelect ? nearbyCategorySelect.value : "all_attractions";
    const radiusInfo = getSelectedNearbyRadius();
    const expectedKey = radiusInfo.meters ? `${dest.toLowerCase()}::${cat}::${radiusInfo.meters}` : "";

    if (lastNearbyResponse && lastNearbyResponseKey === expectedKey) {
        currentNearbyPage = 1;
        renderNearbyPlacesView(lastNearbyResponse, nearbyQueryInput ? nearbyQueryInput.value : "", lastNearbyFromCache);
        return true;
    }
    return false;
}

function onNearbyCardClick(event, index) {
    if (event.target.closest("a")) return;
    highlightNearbyCard(index, { scrollCard: false, focusMap: true });
}

function clearNearbySearch() {
    if (activeNearbyController) {
        activeNearbyController.abort("cleared");
        activeNearbyController = null;
    }
    isNearbySearching = false;
    activeNearbySignature = "";
    lastNearbyResponse = null;
    lastNearbyResponseKey = "";
    currentNearbyPlaces = [];
    currentNearbyPage = 1;

    const destInput = document.getElementById("nearbyDestination");
    if (destInput) destInput.value = "";
    if (nearbyQueryInput) nearbyQueryInput.value = "";
    if (nearbyCategorySelect) nearbyCategorySelect.value = "all_attractions";
    if (nearbyRadiusSelect) nearbyRadiusSelect.value = "5000";
    if (nearbyCustomRadiusInput) nearbyCustomRadiusInput.value = "";
    syncCustomRadiusVisibility();
    syncClearKeywordButton();

    if (nearbyFilterPills) {
        nearbyFilterPills.querySelectorAll(".chip-btn").forEach(btn => {
            btn.classList.toggle("active-chip", btn.dataset.category === "all_attractions");
        });
    }
    clearNearbyValidationError();
    if (nearbyMapEl) nearbyMapEl.classList.add("hidden");
    if (window.nearbyMap) {
        window.nearbyMap.remove();
        window.nearbyMap = null;
    }
    nearbyResults.innerHTML = "";
    nearbyStatus.innerHTML = `<p class="empty-state">Enter a city above to discover top-ranked tourist attractions on the interactive map.</p>`;
    if (destInput) destInput.focus();
}

async function searchNearbyPlaces({ forceRefresh = false } = {}) {
    const destInput = document.getElementById("nearbyDestination");
    if (!destInput || !nearbyCategorySelect) return;

    const destination = destInput.value.trim();
    const category = nearbyCategorySelect.value;
    const radiusInfo = getSelectedNearbyRadius();
    const query = nearbyQueryInput ? nearbyQueryInput.value.trim() : "";

    if (nearbyFilterPills) {
        nearbyFilterPills.querySelectorAll(".chip-btn").forEach(btn => {
            btn.classList.toggle("active-chip", btn.dataset.category === category);
        });
    }

    if (!destination) {
        showNearbyValidationError("Please enter a destination or city name before searching.");
        destInput.focus();
        return;
    }
    if (radiusInfo.error) {
        showNearbyValidationError(radiusInfo.error);
        if (nearbyCustomRadiusInput) nearbyCustomRadiusInput.focus();
        return;
    }
    clearNearbyValidationError();

    const radius = radiusInfo.meters;
    const radiusKmLabel = radiusInfo.labelKm;
    const cacheKey = `${destination.toLowerCase()}::${category}::${radius}`;
    const signature = `${cacheKey}::${forceRefresh ? "refresh" : "normal"}`;

    // Prevent duplicate simultaneous requests for the same parameters
    if (isNearbySearching && signature === activeNearbySignature) {
        return;
    }

    // Check frontend TTL cache unless Refresh was clicked
    if (!forceRefresh) {
        const cachedEntry = nearbyClientCache.get(cacheKey);
        if (cachedEntry && (Date.now() - cachedEntry.timestamp) < NEARBY_CACHE_TTL_MS) {
            lastNearbyResponse = cachedEntry.data;
            lastNearbyResponseKey = cacheKey;
            lastNearbyFromCache = true;
            currentNearbyPage = 1;
            renderNearbyPlacesView(cachedEntry.data, query, true);
            return;
        }
    }

    // Abort any older in-flight request for different parameters
    if (activeNearbyController) {
        activeNearbyController.abort("superseded");
    }

    const controller = new AbortController();
    activeNearbyController = controller;
    activeNearbySignature = signature;
    isNearbySearching = true;
    let timedOut = false;

    const timeoutMs = radius > 5000 ? 40000 : 35000;
    const timeoutId = setTimeout(() => {
        timedOut = true;
        controller.abort("timeout");
    }, timeoutMs);

    if (nearbySearchBtn) {
        nearbySearchBtn.disabled = true;
        nearbySearchBtn.textContent = "Searching...";
    }
    if (nearbyRefreshBtn) nearbyRefreshBtn.disabled = true;

    const largeHint = radius >= 10000 ? " Large-radius searches may take a few extra seconds." : "";
    nearbyStatus.innerHTML = loaderHTML(`Searching places near ${destination} (${radiusKmLabel} km radius)...${largeHint}`);
    nearbyResults.innerHTML = "";

    try {
        const refreshParam = forceRefresh ? "&refresh=1" : "";
        const url = `/api/nearby?destination=${encodeURIComponent(destination)}&category=${encodeURIComponent(category)}&radius=${radius}${refreshParam}`;
        const data = await apiRequest(url, { signal: controller.signal });

        nearbyClientCache.set(cacheKey, { timestamp: Date.now(), data });
        lastNearbyResponse = data;
        lastNearbyResponseKey = cacheKey;
        lastNearbyFromCache = false;
        currentNearbyPage = 1;
        renderNearbyPlacesView(data, query, false);
    } catch (err) {
        if (err && err.name === "AbortError" && !timedOut) {
            return;
        }
        if (typeof L !== "undefined" && nearbyMapEl) {
            try {
                const center = await geocodePlace(destination);
                nearbyMapEl.classList.remove("hidden");
                if (window.nearbyMap) {
                    window.nearbyMap.remove();
                    window.nearbyMap = null;
                }
                window.nearbyMap = L.map("nearbyMap").setView([center.lat, center.lon], 13);
                L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
                    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                }).addTo(window.nearbyMap);
                L.circleMarker([center.lat, center.lon], {
                    radius: 9,
                    color: "#ffffff",
                    fillColor: "#ff5e7e",
                    fillOpacity: 0.95
                }).addTo(window.nearbyMap).bindPopup(`<strong>${safeHTML(destination)}</strong>`).openPopup();
                setTimeout(() => window.nearbyMap.invalidateSize(), 200);
            } catch (_) {
                if (nearbyMapEl) nearbyMapEl.classList.add("hidden");
            }
        }
        const friendlyMsg = timedOut
            ? "Request timed out while waiting for OpenStreetMap servers. Try changing the radius or category and click Retry."
            : (err.message || "Nearby places are temporarily unavailable. Please try again.");
        nearbyStatus.innerHTML = `
            <div class="budget-banner warning">
                <div>⚠️ ${safeHTML(friendlyMsg)}</div>
                <div class="inline-actions" style="margin-top:12px;">
                    <button type="button" class="btn-small" onclick="searchNearbyPlaces({ forceRefresh: true })">Retry Search ↻</button>
                </div>
            </div>
        `;
    } finally {
        clearTimeout(timeoutId);
        if (activeNearbyController === controller) {
            activeNearbyController = null;
            isNearbySearching = false;
            activeNearbySignature = "";
            if (nearbySearchBtn) {
                nearbySearchBtn.disabled = false;
                nearbySearchBtn.textContent = "Explore Attractions 📍";
            }
            if (nearbyRefreshBtn) nearbyRefreshBtn.disabled = false;
        }
    }
}

if (nearbyForm) {
    nearbyForm.addEventListener("submit", event => {
        event.preventDefault();
        searchNearbyPlaces({ forceRefresh: false });
    });
    nearbyForm.addEventListener("input", event => {
        if (event.target.id === "nearbyDestination" && event.target.value.trim()) {
            clearNearbyValidationError();
        }
        if (event.target.id === "nearbyCustomRadiusKm") {
            clearNearbyValidationError();
        }
    });
}

if (nearbyRadiusSelect) {
    syncCustomRadiusVisibility();
    nearbyRadiusSelect.addEventListener("change", () => {
        syncCustomRadiusVisibility();
        clearNearbyValidationError();
        if (nearbyRadiusSelect.value === "custom") {
            if (nearbyCustomRadiusInput) nearbyCustomRadiusInput.focus();
            if (nearbyCustomRadiusInput && nearbyCustomRadiusInput.value.trim() && document.getElementById("nearbyDestination")?.value.trim()) {
                searchNearbyPlaces({ forceRefresh: false });
            }
            return;
        }
        if (document.getElementById("nearbyDestination")?.value.trim()) {
            searchNearbyPlaces({ forceRefresh: false });
        }
    });
}

if (nearbyCustomRadiusInput) {
    nearbyCustomRadiusInput.addEventListener("keydown", event => {
        if (event.key === "Enter") {
            event.preventDefault();
            searchNearbyPlaces({ forceRefresh: false });
        }
    });
}

if (nearbyCategorySelect) {
    nearbyCategorySelect.addEventListener("change", () => {
        const cat = nearbyCategorySelect.value;
        if (nearbyFilterPills) {
            nearbyFilterPills.querySelectorAll(".chip-btn").forEach(btn => {
                btn.classList.toggle("active-chip", btn.dataset.category === cat);
            });
        }
        if (document.getElementById("nearbyDestination")?.value.trim()) {
            searchNearbyPlaces({ forceRefresh: false });
        }
    });
}

if (nearbyQueryInput) {
    syncClearKeywordButton();
    nearbyQueryInput.addEventListener("input", () => {
        applyKeywordFilterLocally();
    });
    nearbyQueryInput.addEventListener("keydown", event => {
        if (event.key === "Enter") {
            event.preventDefault();
            if (!applyKeywordFilterLocally() && document.getElementById("nearbyDestination")?.value.trim()) {
                searchNearbyPlaces({ forceRefresh: false });
            }
        }
    });
}

if (clearKeywordBtn) {
    clearKeywordBtn.addEventListener("click", () => {
        clearKeywordFilter();
    });
}

if (nearbyRefreshBtn) {
    nearbyRefreshBtn.addEventListener("click", () => {
        searchNearbyPlaces({ forceRefresh: true });
    });
}

if (nearbyClearBtn) {
    nearbyClearBtn.addEventListener("click", () => {
        clearNearbySearch();
    });
}

if (nearbyFilterPills) {
    nearbyFilterPills.addEventListener("click", event => {
        const pill = event.target.closest(".chip-btn");
        if (!pill) return;
        const category = pill.dataset.category;
        if (nearbyCategorySelect) nearbyCategorySelect.value = category;
        nearbyFilterPills.querySelectorAll(".chip-btn").forEach(btn => {
            btn.classList.toggle("active-chip", btn === pill);
        });
        if (document.getElementById("nearbyDestination").value.trim()) {
            searchNearbyPlaces({ forceRefresh: false });
        }
    });
}

// =====================================================
// LIVE TRANSPORT AVAILABILITY CHECKER (TRAIN, BUS, FLIGHT)
// =====================================================

const transportSearchForm = document.getElementById("transportSearchForm");
const transportOriginInput = document.getElementById("transportOrigin");
const transportDestinationInput = document.getElementById("transportDestination");
const transportTripTypeSelect = document.getElementById("transportTripType");
const transportDepartureInput = document.getElementById("transportDepartureDate");
const transportReturnField = document.getElementById("transportReturnDateField");
const transportReturnInput = document.getElementById("transportReturnDate");
const transportPassengersInput = document.getElementById("transportPassengers");
const transportPassengerTypeSelect = document.getElementById("transportPassengerType");
const transportModeSelect = document.getElementById("transportMode");
const transportSearchBtn = document.getElementById("transportSearchBtn");
const transportSwapBtn = document.getElementById("transportSwapBtn");
const transportResetBtn = document.getElementById("transportResetBtn");
const transportFeedbackEl = document.getElementById("transportFeedback");
const transportResultsEl = document.getElementById("transportResults");

let isTransportSearching = false;
const transportLastResponses = {
    train: null,
    bus: null,
    flight: null
};
const transportFilters = {
    train: { travelClass: "all", timeWindow: "all", sortBy: "departure" },
    bus: { acFilter: "all", coachFilter: "all", sortBy: "fare_asc" },
    flight: { stopsFilter: "all", airlineFilter: "all", sortBy: "fare_asc" }
};

function formatLocalYYYYMMDD(dateObj) {
    const y = dateObj.getFullYear();
    const m = String(dateObj.getMonth() + 1).padStart(2, "0");
    const d = String(dateObj.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
}

function getTodayYYYYMMDD() {
    return formatLocalYYYYMMDD(new Date());
}

function addDaysYYYYMMDD(dateStr, daysToAdd) {
    const base = new Date(dateStr + "T00:00:00");
    if (Number.isNaN(base.getTime())) return getTodayYYYYMMDD();
    base.setDate(base.getDate() + daysToAdd);
    return formatLocalYYYYMMDD(base);
}

function initTransportDateConstraints() {
    const today = getTodayYYYYMMDD();
    if (transportDepartureInput) {
        transportDepartureInput.min = today;
        if (!transportDepartureInput.value) {
            transportDepartureInput.value = addDaysYYYYMMDD(today, 1);
        }
    }
    if (transportReturnInput) {
        transportReturnInput.min = transportDepartureInput?.value || today;
    }
    const plannerStart = document.getElementById("plannerStartDate");
    if (plannerStart) {
        plannerStart.min = today;
    }
}

function syncTransportTripTypeUI() {
    if (!transportTripTypeSelect || !transportReturnField || !transportReturnInput) return;
    const isRoundTrip = transportTripTypeSelect.value === "round_trip";
    transportReturnField.classList.toggle("hidden", !isRoundTrip);
    transportReturnInput.required = isRoundTrip;
    if (isRoundTrip && transportDepartureInput?.value) {
        transportReturnInput.min = transportDepartureInput.value;
        if (!transportReturnInput.value || transportReturnInput.value < transportDepartureInput.value) {
            transportReturnInput.value = addDaysYYYYMMDD(transportDepartureInput.value, 3);
        }
    }
}

function showTransportFeedback(message, isError = true) {
    if (!transportFeedbackEl) return;
    transportFeedbackEl.textContent = message;
    transportFeedbackEl.classList.remove("hidden");
    transportFeedbackEl.style.color = isError ? "#ff9aa2" : "#7effb2";
}

function clearTransportFeedback() {
    if (!transportFeedbackEl) return;
    transportFeedbackEl.textContent = "";
    transportFeedbackEl.classList.add("hidden");
}

function parseTimeMinutesForFilter(timeStr) {
    const match = String(timeStr || "").match(/(\d{2}):(\d{2})/);
    if (!match) return -1;
    return Number(match[1]) * 60 + Number(match[2]);
}

function matchesTimeWindow(timeStr, windowKey) {
    if (windowKey === "all") return true;
    const mins = parseTimeMinutesForFilter(timeStr);
    if (mins < 0) return true;
    const hour = Math.floor(mins / 60);
    if (windowKey === "morning") return hour >= 5 && hour < 12;
    if (windowKey === "afternoon") return hour >= 12 && hour < 17;
    if (windowKey === "evening") return hour >= 17 && hour < 21;
    if (windowKey === "night") return hour >= 21 || hour < 5;
    return true;
}

function formatCheckedAtTimestamp(isoStr) {
    if (!isoStr) return "Just now";
    const parsed = new Date(isoStr);
    if (Number.isNaN(parsed.getTime())) return isoStr;
    return parsed.toLocaleString();
}

function getTransportStatusBadge(payload) {
    const status = payload?.status || "provider_unavailable";
    if (status === "live") {
        return `<span class="status-badge status-badge-live">Live Availability</span>`;
    }
    if (status === "indicative") {
        return `<span class="status-badge status-badge-indicative">Indicative Price</span>`;
    }
    if (status === "demo" || payload?.is_demo) {
        return `<span class="status-badge status-badge-demo">DEMO DATA (Not Live)</span>`;
    }
    if (status === "no_results") {
        return `<span class="status-badge status-badge-unavailable">No Services Found</span>`;
    }
    if (status === "provider_timeout" || status === "provider_error") {
        return `<span class="status-badge status-badge-error">Provider Timeout / Error</span>`;
    }
    return `<span class="status-badge status-badge-unavailable">Provider Unavailable • External Booking</span>`;
}

function formatTransportFare(fare, currency = "INR") {
    if (fare === null || fare === undefined || fare === "") return "Check portal";
    const num = Number(fare);
    if (Number.isNaN(num)) return safeHTML(String(fare));
    const symbol = currency === "INR" ? "₹" : `${safeHTML(currency)} `;
    return `${symbol}${num.toLocaleString("en-IN")}`;
}

function filterAndSortTrains(results) {
    const f = transportFilters.train;
    const filtered = results.filter(item => {
        if (f.travelClass !== "all" && String(item.travel_class || "").toUpperCase() !== f.travelClass.toUpperCase()) {
            return false;
        }
        if (!matchesTimeWindow(item.departure_time, f.timeWindow)) {
            return false;
        }
        return true;
    });
    return filtered.slice().sort((a, b) => {
        if (f.sortBy === "fare_asc") {
            return (Number(a.fare) || 1e9) - (Number(b.fare) || 1e9);
        }
        if (f.sortBy === "duration_asc") {
            return (Number(a.duration_minutes) || 1e9) - (Number(b.duration_minutes) || 1e9);
        }
        if (f.sortBy === "arrival") {
            return String(a.arrival_time || "").localeCompare(String(b.arrival_time || ""));
        }
        return String(a.departure_time || "").localeCompare(String(b.departure_time || ""));
    });
}

function filterAndSortBuses(results) {
    const f = transportFilters.bus;
    const filtered = results.filter(item => {
        if (f.acFilter === "ac" && !item.is_ac) return false;
        if (f.acFilter === "non_ac" && item.is_ac) return false;
        if (f.coachFilter !== "all" && String(item.coach_category || "").toLowerCase() !== f.coachFilter) {
            return false;
        }
        return true;
    });
    return filtered.slice().sort((a, b) => {
        if (f.sortBy === "departure") {
            return String(a.departure_time || "").localeCompare(String(b.departure_time || ""));
        }
        if (f.sortBy === "seats_desc") {
            return (Number(b.available_seats) || 0) - (Number(a.available_seats) || 0);
        }
        return (Number(a.fare) || 1e9) - (Number(b.fare) || 1e9);
    });
}

function filterAndSortFlights(results) {
    const f = transportFilters.flight;
    const filtered = results.filter(item => {
        if (f.stopsFilter === "nonstop" && Number(item.stops) !== 0) return false;
        if (f.stopsFilter === "connecting" && Number(item.stops) < 1) return false;
        if (f.airlineFilter !== "all" && String(item.airline || "") !== f.airlineFilter) return false;
        return true;
    });
    return filtered.slice().sort((a, b) => {
        if (f.sortBy === "departure") {
            return String(a.departure_time || "").localeCompare(String(b.departure_time || ""));
        }
        if (f.sortBy === "duration_asc") {
            return (Number(a.duration_minutes) || 1e9) - (Number(b.duration_minutes) || 1e9);
        }
        return (Number(a.fare) || 1e9) - (Number(b.fare) || 1e9);
    });
}

function renderTrainCardsHTML(items) {
    if (!items.length) {
        return `<p class="empty-state">No trains match the selected filters.</p>`;
    }
    return `<div class="transport-cards-grid">${items.map(t => `
        <article class="transport-card">
            <div class="transport-card-top">
                <div>
                    <div class="transport-card-title">${safeHTML(t.train_name)}</div>
                    <div class="transport-card-sub">Train #${safeHTML(t.train_number || "N/A")} • ${safeHTML(t.direction || "Outbound")}</div>
                </div>
                <div class="transport-fare">${formatTransportFare(t.fare, t.currency)}</div>
            </div>
            <div class="transport-route-line">
                <div><strong>${safeHTML(t.departure_time || "--")}</strong><br><small>${safeHTML(t.source_station)}</small></div>
                <div class="transport-route-arrow">${safeHTML(t.duration || "")}<br>───🚆──→</div>
                <div style="text-align:right;"><strong>${safeHTML(t.arrival_time || "--")}</strong><br><small>${safeHTML(t.destination_station)}</small></div>
            </div>
            <div class="transport-tags-row">
                ${t.travel_class ? `<span class="transport-pill">Class: ${safeHTML(t.travel_class)}</span>` : ""}
                ${t.availability_status ? `<span class="transport-pill">${safeHTML(t.availability_status)}</span>` : ""}
                ${t.available_seats !== null && t.available_seats !== undefined ? `<span class="transport-pill">Seats: ${safeHTML(String(t.available_seats))}</span>` : ""}
                ${t.is_demo ? `<span class="status-badge status-badge-demo">DEMO DATA</span>` : ""}
            </div>
            <a href="${safeHTML(t.booking_url || "https://www.irctc.co.in/nget/train-search")}" target="_blank" rel="noopener" class="place-link">
                Check / Book on IRCTC →
            </a>
        </article>
    `).join("")}</div>`;
}

function renderBusCardsHTML(items) {
    if (!items.length) {
        return `<p class="empty-state">No buses match the selected filters.</p>`;
    }
    return `<div class="transport-cards-grid">${items.map(b => `
        <article class="transport-card">
            <div class="transport-card-top">
                <div>
                    <div class="transport-card-title">${safeHTML(b.operator)}</div>
                    <div class="transport-card-sub">${safeHTML(b.bus_type)} • ${safeHTML(b.direction || "Outbound")}</div>
                </div>
                <div class="transport-fare">${formatTransportFare(b.fare, b.currency)}</div>
            </div>
            <div class="transport-route-line">
                <div><strong>${safeHTML(b.departure_time || "--")}</strong><br><small>${safeHTML(b.boarding_point)}</small></div>
                <div class="transport-route-arrow">${safeHTML(b.duration || "")}<br>───🚌──→</div>
                <div style="text-align:right;"><strong>${safeHTML(b.arrival_time || "--")}</strong><br><small>${safeHTML(b.dropping_point)}</small></div>
            </div>
            <div class="transport-tags-row">
                <span class="transport-pill">${b.is_ac ? "AC" : "Non-AC"} • ${safeHTML(b.coach_category || "Standard")}</span>
                ${b.available_seats !== null && b.available_seats !== undefined ? `<span class="transport-pill">Available Seats: ${safeHTML(String(b.available_seats))}</span>` : ""}
                ${b.is_demo ? `<span class="status-badge status-badge-demo">DEMO DATA</span>` : ""}
            </div>
            ${b.cancellation_policy ? `<p class="place-meta">${safeHTML(b.cancellation_policy)}</p>` : ""}
            <a href="${safeHTML(b.booking_url || "https://www.redbus.in/")}" target="_blank" rel="noopener" class="place-link">
                View Seats / Book →
            </a>
        </article>
    `).join("")}</div>`;
}

function renderFlightCardsHTML(items) {
    if (!items.length) {
        return `<p class="empty-state">No flights match the selected filters.</p>`;
    }
    return `<div class="transport-cards-grid">${items.map(fl => {
        const stopsLabel = Number(fl.stops) === 0 ? "Non-Stop" : `${fl.stops} Stop${Number(fl.stops) > 1 ? "s" : ""}`;
        const depShort = String(fl.departure_time || "").replace("T", " ").slice(0, 16);
        const arrShort = String(fl.arrival_time || "").replace("T", " ").slice(0, 16);
        return `
            <article class="transport-card">
                <div class="transport-card-top">
                    <div>
                        <div class="transport-card-title">${safeHTML(fl.airline)} (${safeHTML(fl.flight_number || "")})</div>
                        <div class="transport-card-sub">${safeHTML(fl.direction || "One-Way")} • ${fl.price_confirmed ? "Confirmed Fare" : "Indicative Fare"}</div>
                    </div>
                    <div class="transport-fare">${formatTransportFare(fl.fare, fl.currency)}</div>
                </div>
                <div class="transport-route-line">
                    <div><strong>${safeHTML(fl.departure_airport)}</strong><br><small>${safeHTML(depShort)}</small></div>
                    <div class="transport-route-arrow">${safeHTML(fl.duration || "")}<br>${safeHTML(stopsLabel)}</div>
                    <div style="text-align:right;"><strong>${safeHTML(fl.arrival_airport)}</strong><br><small>${safeHTML(arrShort)}</small></div>
                </div>
                ${fl.return_leg ? `<div class="transport-card-sub">Return leg: ${safeHTML(fl.return_leg.replace(/T/g, " "))}</div>` : ""}
                <div class="transport-tags-row">
                    <span class="transport-pill">${safeHTML(stopsLabel)}</span>
                    ${fl.baggage ? `<span class="transport-pill">${safeHTML(fl.baggage)}</span>` : ""}
                    ${fl.is_demo ? `<span class="status-badge status-badge-demo">DEMO DATA</span>` : ""}
                </div>
                <a href="${safeHTML(fl.booking_url || "https://www.google.com/travel/flights")}" target="_blank" rel="noopener" class="place-link">
                    View Offer / Book →
                </a>
            </article>
        `;
    }).join("")}</div>`;
}

function renderSingleTransportModePanel(mode, payload) {
    if (!payload) return "";
    const titles = {
        train: "🚆 Indian Railways (Trains)",
        bus: "🚌 Intercity Buses",
        flight: "✈️ Flights"
    };
    const results = Array.isArray(payload.results) ? payload.results : [];
    const checkedLabel = formatCheckedAtTimestamp(payload.checked_at);

    let bodyHTML = "";
    if (results.length > 0) {
        if (mode === "train") {
            const classes = Array.from(new Set(results.map(r => r.travel_class).filter(Boolean)));
            const filtered = filterAndSortTrains(results);
            bodyHTML = `
                <div class="transport-filter-bar">
                    <select onchange="updateTransportFilter('train', 'travelClass', this.value)" aria-label="Filter train class">
                        <option value="all">All Classes</option>
                        ${classes.map(c => `<option value="${safeHTML(c)}" ${transportFilters.train.travelClass === c ? "selected" : ""}>Class ${safeHTML(c)}</option>`).join("")}
                    </select>
                    <select onchange="updateTransportFilter('train', 'timeWindow', this.value)" aria-label="Filter train departure time">
                        <option value="all" ${transportFilters.train.timeWindow === "all" ? "selected" : ""}>Any Departure Time</option>
                        <option value="morning" ${transportFilters.train.timeWindow === "morning" ? "selected" : ""}>Morning (05:00–12:00)</option>
                        <option value="afternoon" ${transportFilters.train.timeWindow === "afternoon" ? "selected" : ""}>Afternoon (12:00–17:00)</option>
                        <option value="evening" ${transportFilters.train.timeWindow === "evening" ? "selected" : ""}>Evening (17:00–21:00)</option>
                        <option value="night" ${transportFilters.train.timeWindow === "night" ? "selected" : ""}>Night (21:00–05:00)</option>
                    </select>
                    <select onchange="updateTransportFilter('train', 'sortBy', this.value)" aria-label="Sort trains">
                        <option value="departure" ${transportFilters.train.sortBy === "departure" ? "selected" : ""}>Sort: Departure Time</option>
                        <option value="arrival" ${transportFilters.train.sortBy === "arrival" ? "selected" : ""}>Sort: Arrival Time</option>
                        <option value="fare_asc" ${transportFilters.train.sortBy === "fare_asc" ? "selected" : ""}>Sort: Lowest Fare</option>
                        <option value="duration_asc" ${transportFilters.train.sortBy === "duration_asc" ? "selected" : ""}>Sort: Shortest Duration</option>
                    </select>
                </div>
                ${renderTrainCardsHTML(filtered)}
            `;
        } else if (mode === "bus") {
            const filtered = filterAndSortBuses(results);
            bodyHTML = `
                <div class="transport-filter-bar">
                    <select onchange="updateTransportFilter('bus', 'acFilter', this.value)" aria-label="Filter bus AC">
                        <option value="all" ${transportFilters.bus.acFilter === "all" ? "selected" : ""}>AC &amp; Non-AC</option>
                        <option value="ac" ${transportFilters.bus.acFilter === "ac" ? "selected" : ""}>AC Only</option>
                        <option value="non_ac" ${transportFilters.bus.acFilter === "non_ac" ? "selected" : ""}>Non-AC Only</option>
                    </select>
                    <select onchange="updateTransportFilter('bus', 'coachFilter', this.value)" aria-label="Filter bus seat type">
                        <option value="all" ${transportFilters.bus.coachFilter === "all" ? "selected" : ""}>Sleeper &amp; Seater</option>
                        <option value="sleeper" ${transportFilters.bus.coachFilter === "sleeper" ? "selected" : ""}>Sleeper Only</option>
                        <option value="seater" ${transportFilters.bus.coachFilter === "seater" ? "selected" : ""}>Seater Only</option>
                    </select>
                    <select onchange="updateTransportFilter('bus', 'sortBy', this.value)" aria-label="Sort buses">
                        <option value="fare_asc" ${transportFilters.bus.sortBy === "fare_asc" ? "selected" : ""}>Sort: Lowest Price</option>
                        <option value="departure" ${transportFilters.bus.sortBy === "departure" ? "selected" : ""}>Sort: Departure Time</option>
                        <option value="seats_desc" ${transportFilters.bus.sortBy === "seats_desc" ? "selected" : ""}>Sort: Available Seats</option>
                    </select>
                </div>
                ${renderBusCardsHTML(filtered)}
            `;
        } else if (mode === "flight") {
            const airlines = Array.from(new Set(results.map(r => r.airline).filter(Boolean)));
            const filtered = filterAndSortFlights(results);
            bodyHTML = `
                <div class="transport-filter-bar">
                    <select onchange="updateTransportFilter('flight', 'stopsFilter', this.value)" aria-label="Filter flight stops">
                        <option value="all" ${transportFilters.flight.stopsFilter === "all" ? "selected" : ""}>All Flights</option>
                        <option value="nonstop" ${transportFilters.flight.stopsFilter === "nonstop" ? "selected" : ""}>Non-Stop Only</option>
                        <option value="connecting" ${transportFilters.flight.stopsFilter === "connecting" ? "selected" : ""}>Connecting (1+ Stop)</option>
                    </select>
                    <select onchange="updateTransportFilter('flight', 'airlineFilter', this.value)" aria-label="Filter flight airline">
                        <option value="all">All Airlines</option>
                        ${airlines.map(a => `<option value="${safeHTML(a)}" ${transportFilters.flight.airlineFilter === a ? "selected" : ""}>${safeHTML(a)}</option>`).join("")}
                    </select>
                    <select onchange="updateTransportFilter('flight', 'sortBy', this.value)" aria-label="Sort flights">
                        <option value="fare_asc" ${transportFilters.flight.sortBy === "fare_asc" ? "selected" : ""}>Sort: Lowest Fare</option>
                        <option value="departure" ${transportFilters.flight.sortBy === "departure" ? "selected" : ""}>Sort: Departure Time</option>
                        <option value="duration_asc" ${transportFilters.flight.sortBy === "duration_asc" ? "selected" : ""}>Sort: Shortest Duration</option>
                    </select>
                </div>
                ${renderFlightCardsHTML(filtered)}
            `;
        }
    } else {
        const messageText = payload.status === "no_results"
            ? "No services found for the selected date"
            : (payload.message || payload.error || "Live provider is temporarily unavailable.");
        bodyHTML = `
            <div class="transport-notice-box">
                <p><strong>${safeHTML(payload.data_type || "Provider Notice")}:</strong> ${safeHTML(messageText)}</p>
                ${payload.booking_url ? `
                    <a href="${safeHTML(payload.booking_url)}" target="_blank" rel="noopener" class="place-link">
                        Continue to Official ${mode === "train" ? "IRCTC" : mode === "bus" ? "redBus" : "Flight"} Search →
                    </a>
                ` : ""}
            </div>
        `;
    }

    const demoBanner = payload.is_demo
        ? `<div class="budget-banner warning" style="margin-bottom:10px;"><strong>DEMO DATA:</strong> ${safeHTML(payload.disclaimer || "Simulated data for development only. Do not use for actual travel.")}</div>`
        : "";

    return `
        <section class="transport-mode-panel" data-transport-panel="${mode}">
            <div class="transport-mode-header">
                <h3>${titles[mode]}</h3>
                ${getTransportStatusBadge(payload)}
            </div>
            <div class="transport-meta-row">
                <span>Provider: <strong>${safeHTML(payload.provider || "External Portal")}</strong></span>
                <span>•</span>
                <span>Status: <strong>${safeHTML(payload.data_type || payload.status)}</strong></span>
                <span>•</span>
                <span>Last Checked: ${safeHTML(checkedLabel)}</span>
            </div>
            ${demoBanner}
            ${bodyHTML}
            <p class="transport-disclaimer">ℹ️ ${safeHTML(payload.disclaimer || "Seats and ticket prices can change before final booking on the operator portal.")}</p>
        </section>
    `;
}

function renderAllTransportResults(modesOrder) {
    if (!transportResultsEl) return;
    const html = modesOrder
        .map(m => renderSingleTransportModePanel(m, transportLastResponses[m]))
        .filter(Boolean)
        .join("");
    transportResultsEl.innerHTML = html
        ? `<div class="transport-results-stack">${html}</div>`
        : `<p class="empty-state">No transport results to display.</p>`;
}

function updateTransportFilter(mode, key, value) {
    if (!transportFilters[mode]) return;
    transportFilters[mode][key] = value;
    const activeModes = ["train", "bus", "flight"].filter(m => transportLastResponses[m]);
    renderAllTransportResults(activeModes);
}

function validateTransportFormInputs() {
    const origin = transportOriginInput?.value.trim() || "";
    const destination = transportDestinationInput?.value.trim() || "";
    const tripType = transportTripTypeSelect?.value || "one_way";
    const departureDate = transportDepartureInput?.value || "";
    const returnDate = transportReturnInput?.value || "";
    const passengers = Number(transportPassengersInput?.value || 1);
    const passengerType = transportPassengerTypeSelect?.value || "adult";
    const mode = transportModeSelect?.value || "all";

    if (!origin || !destination) {
        return { error: "Please enter both an origin city and a destination city." };
    }
    if (origin.toLowerCase() === destination.toLowerCase()) {
        return { error: "Origin and destination cannot be the same." };
    }
    if (!departureDate) {
        return { error: "Please choose a departure date." };
    }
    const today = getTodayYYYYMMDD();
    if (departureDate < today) {
        return { error: "Departure date cannot be in the past." };
    }
    if (tripType === "round_trip") {
        if (!returnDate) {
            return { error: "Please choose a return date for your round-trip search." };
        }
        if (returnDate < departureDate) {
            return { error: "Return date cannot be earlier than departure date." };
        }
    }
    if (!Number.isInteger(passengers) || passengers < 1 || passengers > 20) {
        return { error: "Number of passengers must be between 1 and 20." };
    }

    return {
        payload: {
            origin,
            destination,
            departure_date: departureDate,
            return_date: tripType === "round_trip" ? returnDate : "",
            trip_type: tripType,
            passengers,
            passenger_type: passengerType
        },
        mode
    };
}

async function fetchSingleTransportMode(mode, queryPayload) {
    const endpointMap = {
        train: "/api/transport/trains",
        bus: "/api/transport/buses",
        flight: "/api/transport/flights"
    };
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 20000);
    try {
        return await apiRequest(endpointMap[mode], {
            method: "POST",
            body: JSON.stringify(queryPayload),
            signal: controller.signal
        });
    } catch (err) {
        const isAbort = err && err.name === "AbortError";
        return {
            mode,
            status: isAbort ? "provider_timeout" : "provider_error",
            data_type: isAbort ? "Request Timed Out" : "Backend / Provider Error",
            provider: mode === "train" ? "IRCTC TIES" : mode === "bus" ? "Bus Partner API" : "Amadeus Flight API",
            error: isAbort ? "The transport availability request timed out after 20 seconds." : err.message,
            message: isAbort ? "The transport availability request timed out after 20 seconds." : err.message,
            results: [],
            booking_url: mode === "train"
                ? "https://www.irctc.co.in/nget/train-search"
                : mode === "bus"
                    ? "https://www.redbus.in/"
                    : `https://www.google.com/travel/flights?q=${encodeURIComponent(`Flights from ${queryPayload.origin} to ${queryPayload.destination} on ${queryPayload.departure_date}`)}`,
            checked_at: new Date().toISOString(),
            disclaimer: "Seats and ticket fares change continuously on official booking portals."
        };
    } finally {
        clearTimeout(timer);
    }
}

async function runTransportAvailabilitySearch() {
    if (isTransportSearching) return;
    clearTransportFeedback();

    const validation = validateTransportFormInputs();
    if (validation.error) {
        showTransportFeedback(validation.error, true);
        return;
    }

    const { payload, mode } = validation;
    const modesToQuery = mode === "all" ? ["train", "bus", "flight"] : [mode];

    isTransportSearching = true;
    if (transportSearchBtn) {
        transportSearchBtn.disabled = true;
        transportSearchBtn.textContent = "Checking Availability...";
    }
    if (transportResultsEl) {
        transportResultsEl.innerHTML = loaderHTML(
            `Checking ${mode === "all" ? "train, bus, and flight" : mode} availability for ${payload.origin} → ${payload.destination}...`
        );
    }

    transportLastResponses.train = null;
    transportLastResponses.bus = null;
    transportLastResponses.flight = null;

    // Reset mode-specific filters on new route search
    transportFilters.train = { travelClass: "all", timeWindow: "all", sortBy: "departure" };
    transportFilters.bus = { acFilter: "all", coachFilter: "all", sortBy: "fare_asc" };
    transportFilters.flight = { stopsFilter: "all", airlineFilter: "all", sortBy: "fare_asc" };

    try {
        const responses = await Promise.all(
            modesToQuery.map(m => fetchSingleTransportMode(m, payload))
        );
        modesToQuery.forEach((m, idx) => {
            transportLastResponses[m] = responses[idx];
        });
        renderAllTransportResults(modesToQuery);
    } finally {
        isTransportSearching = false;
        if (transportSearchBtn) {
            transportSearchBtn.disabled = false;
            transportSearchBtn.textContent = "Check Transport Availability 🔍";
        }
    }
}

function parseTripDatesForTransport(trip) {
    const today = getTodayYYYYMMDD();
    const defaultDep = addDaysYYYYMMDD(today, 1);
    const days = Math.max(1, Number(trip?.days || 1));

    if (trip?.startDate && /^\d{4}-\d{2}-\d{2}$/.test(trip.startDate)) {
        const dep = trip.startDate >= today ? trip.startDate : defaultDep;
        const retRaw = trip.endDate && /^\d{4}-\d{2}-\d{2}$/.test(trip.endDate)
            ? trip.endDate
            : addDaysYYYYMMDD(dep, Math.max(0, days - 1));
        const ret = retRaw >= dep ? retRaw : dep;
        return {
            departureDate: dep,
            returnDate: days > 1 ? ret : "",
            tripType: days > 1 && ret >= dep ? "round_trip" : "one_way"
        };
    }

    const isoMatches = String(trip?.dates || "").match(/\d{4}-\d{2}-\d{2}/g);
    if (isoMatches && isoMatches.length >= 1) {
        const dep = isoMatches[0] >= today ? isoMatches[0] : defaultDep;
        if (isoMatches.length >= 2) {
            const ret = isoMatches[1] >= dep ? isoMatches[1] : addDaysYYYYMMDD(dep, Math.max(0, days - 1));
            return { departureDate: dep, returnDate: ret, tripType: "round_trip" };
        }
        return {
            departureDate: dep,
            returnDate: days > 1 ? addDaysYYYYMMDD(dep, days - 1) : "",
            tripType: days > 1 ? "round_trip" : "one_way"
        };
    }

    return {
        departureDate: defaultDep,
        returnDate: days > 1 ? addDaysYYYYMMDD(defaultDep, days - 1) : "",
        tripType: days > 1 ? "round_trip" : "one_way"
    };
}

function launchTransportCheckFromTrip(trip) {
    if (!trip) {
        showToast("Please select or generate a trip first.");
        return;
    }

    const parsedDates = parseTripDatesForTransport(trip);
    const originVal = String(trip.origin || "").trim();
    const destVal = String(trip.destination || "").trim();
    const passengersVal = Math.max(1, Math.min(20, Number(trip.travelers || 1)));

    if (transportOriginInput) transportOriginInput.value = originVal;
    if (transportDestinationInput) transportDestinationInput.value = destVal;
    if (transportPassengersInput) transportPassengersInput.value = String(passengersVal);
    if (transportTripTypeSelect) transportTripTypeSelect.value = parsedDates.tripType;
    if (transportDepartureInput) transportDepartureInput.value = parsedDates.departureDate;
    syncTransportTripTypeUI();
    if (transportReturnInput && parsedDates.tripType === "round_trip") {
        transportReturnInput.value = parsedDates.returnDate;
    }
    if (transportModeSelect) transportModeSelect.value = "all";

    showPage("transport");

    if (originVal && destVal && originVal.toLowerCase() !== destVal.toLowerCase()) {
        runTransportAvailabilitySearch();
    } else {
        showTransportFeedback("Please enter your starting city to check transport availability.", false);
        transportOriginInput?.focus();
    }
}

function checkCurrentTripTransport() {
    launchTransportCheckFromTrip(window.currentTrip);
}

function checkSavedTripTransport(tripId) {
    const trip = TripStorageService.getAll().find(t => t.id === tripId);
    if (!trip) {
        showToast("Saved trip not found.");
        return;
    }
    launchTransportCheckFromTrip(trip);
}

initTransportDateConstraints();
syncTransportTripTypeUI();

if (transportTripTypeSelect) {
    transportTripTypeSelect.addEventListener("change", syncTransportTripTypeUI);
}

if (transportDepartureInput) {
    transportDepartureInput.addEventListener("change", () => {
        if (transportReturnInput && transportDepartureInput.value) {
            transportReturnInput.min = transportDepartureInput.value;
            if (transportReturnInput.value && transportReturnInput.value < transportDepartureInput.value) {
                transportReturnInput.value = transportDepartureInput.value;
            }
        }
    });
}

if (transportSwapBtn) {
    transportSwapBtn.addEventListener("click", () => {
        if (!transportOriginInput || !transportDestinationInput) return;
        const temp = transportOriginInput.value;
        transportOriginInput.value = transportDestinationInput.value;
        transportDestinationInput.value = temp;
    });
}

if (transportResetBtn) {
    transportResetBtn.addEventListener("click", () => {
        if (transportSearchForm) transportSearchForm.reset();
        clearTransportFeedback();
        initTransportDateConstraints();
        syncTransportTripTypeUI();
        if (transportResultsEl) {
            transportResultsEl.innerHTML = `<p class="empty-state">Enter your route, travel dates, and transport mode above to check live provider status or open official booking portals.</p>`;
        }
    });
}

if (transportSearchForm) {
    transportSearchForm.addEventListener("submit", event => {
        event.preventDefault();
        if (typeof syncTransportAnimationBanner === "function") {
            syncTransportAnimationBanner(transportModeSelect?.value || "all");
        }
        runTransportAvailabilitySearch();
    });
}

if (transportModeSelect) {
    transportModeSelect.addEventListener("change", () => {
        if (typeof syncTransportAnimationBanner === "function") {
            syncTransportAnimationBanner(transportModeSelect.value);
        }
    });
}

// =====================================================
// LOTTIE & CSS ANIMATION CONTROLLER (LAZY + ACCESSIBLE)
// =====================================================

const lottieInstances = new Map();
const lottieLoadAttempted = new Set();
let activeAnimPageId = "home";

function prefersReducedMotion() {
    return typeof window !== "undefined" &&
        typeof window.matchMedia === "function" &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function getFallbackSVGMarkup(kind) {
    switch (kind) {
        case "plane":
            return `<svg width="110" height="56" viewBox="0 0 120 60" fill="none"><path d="M12 34h64l24-8-20-6H44L24 8H16l10 14H8l-4-6H0l4 18z" fill="#42e8d5"/></svg>`;
        case "globe":
            return `<svg width="140" height="140" viewBox="0 0 140 140" fill="none"><circle cx="70" cy="70" r="56" fill="#062040" stroke="#42e8d5" stroke-width="3"/><ellipse cx="70" cy="70" rx="28" ry="56" stroke="#42e8d5" stroke-opacity="0.55" stroke-width="2"/><line x1="14" y1="70" x2="126" y2="70" stroke="#42e8d5" stroke-opacity="0.55" stroke-width="2"/></svg>`;
        case "walker":
            return `<svg width="70" height="84" viewBox="0 0 80 96" fill="none"><rect x="14" y="34" width="16" height="28" rx="6" fill="#f59e0b"/><circle cx="42" cy="20" r="11" fill="#fbd3b6"/><rect x="30" y="33" width="22" height="30" rx="8" fill="#1e88e5"/><line x1="36" y1="63" x2="28" y2="86" stroke="#93c5fd" stroke-width="6" stroke-linecap="round"/><line x1="46" y1="63" x2="54" y2="86" stroke="#42e8d5" stroke-width="6" stroke-linecap="round"/></svg>`;
        case "train":
            return `<svg width="170" height="56" viewBox="0 0 180 60" fill="none"><rect x="8" y="16" width="84" height="30" rx="6" fill="#1e40af"/><path d="M98 16h54l18 16v14H98V16z" fill="#0ea5e9"/><rect x="98" y="36" width="72" height="6" fill="#ffd166"/><circle cx="28" cy="50" r="6" fill="#42e8d5"/><circle cx="72" cy="50" r="6" fill="#42e8d5"/><circle cx="122" cy="50" r="6" fill="#42e8d5"/><circle cx="154" cy="50" r="6" fill="#42e8d5"/></svg>`;
        case "bus":
            return `<svg width="130" height="56" viewBox="0 0 140 60" fill="none"><path d="M10 14h104l14 14v18H10V14z" fill="#fb923c"/><rect x="18" y="20" width="24" height="12" rx="2" fill="#e0f2fe"/><rect x="48" y="20" width="24" height="12" rx="2" fill="#e0f2fe"/><rect x="78" y="20" width="24" height="12" rx="2" fill="#e0f2fe"/><circle cx="34" cy="48" r="8" fill="#0f172a" stroke="#42e8d5" stroke-width="2.5"/><circle cx="104" cy="48" r="8" fill="#0f172a" stroke="#42e8d5" stroke-width="2.5"/></svg>`;
        case "weather":
            return `<svg width="88" height="88" viewBox="0 0 96 96" fill="none"><circle cx="42" cy="40" r="18" fill="#ffd166"/><ellipse cx="56" cy="56" rx="24" ry="12" fill="#e2f5ff"/></svg>`;
        case "nearby":
            return `<svg width="150" height="72" viewBox="0 0 160 80" fill="none"><path d="M20 56 L80 26 L140 52" stroke="#42e8d5" stroke-width="2.5" stroke-dasharray="6 4"/><circle cx="20" cy="56" r="7" fill="#42e8d5"/><circle cx="80" cy="26" r="8" fill="#fb7185"/><circle cx="140" cy="52" r="7" fill="#42e8d5"/></svg>`;
        case "assistant":
            return `<svg width="56" height="56" viewBox="0 0 64 64" fill="none"><rect x="12" y="16" width="40" height="32" rx="12" fill="#0e2a4d" stroke="#42e8d5" stroke-width="2"/><circle cx="25" cy="31" r="4" fill="#42e8d5"/><circle cx="39" cy="31" r="4" fill="#42e8d5"/></svg>`;
        default:
            return `<svg width="48" height="48" viewBox="0 0 48 48" fill="none"><circle cx="24" cy="24" r="18" stroke="#42e8d5" stroke-width="2.5"/></svg>`;
    }
}

function renderLottieFallback(slotEl) {
    if (!slotEl) return;
    slotEl.innerHTML = getFallbackSVGMarkup(slotEl.dataset.fallback || "globe");
}

function resolveAnimationAssetPath(relPath) {
    if (window.location.port === "5500") {
        return relPath;
    }
    return relPath.startsWith("/") ? relPath : `${API_BASE_URL}/${relPath}`;
}

function initLottieSlot(slotEl, { loop = true, autoplay = true, oneShotStopOnEnd = false } = {}) {
    if (!slotEl || !slotEl.id) return null;
    const path = slotEl.dataset.lottie;
    if (!path) return null;

    if (lottieInstances.has(slotEl.id)) {
        return lottieInstances.get(slotEl.id);
    }
    if (lottieLoadAttempted.has(slotEl.id)) {
        return null;
    }
    lottieLoadAttempted.add(slotEl.id);

    if (typeof window.lottie === "undefined" || typeof window.lottie.loadAnimation !== "function") {
        renderLottieFallback(slotEl);
        return null;
    }

    const reduced = prefersReducedMotion();
    try {
        slotEl.innerHTML = "";
        const anim = window.lottie.loadAnimation({
            container: slotEl,
            renderer: "svg",
            loop: reduced ? false : loop,
            autoplay: reduced ? false : autoplay,
            path: resolveAnimationAssetPath(path)
        });
        anim.addEventListener("data_failed", () => {
            lottieInstances.delete(slotEl.id);
            renderLottieFallback(slotEl);
        });
        if (reduced) {
            anim.addEventListener("DOMLoaded", () => anim.goToAndStop(0, true));
        }
        if (oneShotStopOnEnd) {
            slotEl.dataset.walkFinished = "false";
        }
        lottieInstances.set(slotEl.id, anim);
        return anim;
    } catch (_) {
        renderLottieFallback(slotEl);
        return null;
    }
}

function replayPlannerWalker() {
    const mover = document.getElementById("plannerWalkerMover");
    const walkerSlot = document.getElementById("lottiePlannerWalker");
    if (!mover || !walkerSlot || prefersReducedMotion()) return;

    walkerSlot.dataset.walkFinished = "false";
    mover.style.animation = "none";
    void mover.offsetWidth;
    mover.style.animation = "";

    const anim = lottieInstances.get("lottiePlannerWalker");
    if (anim) {
        anim.goToAndPlay(0, true);
    }
}

function activatePageAnimations(pageId) {
    activeAnimPageId = pageId || "home";
    const reduced = prefersReducedMotion();

    // Pause all currently loaded Lottie instances not on the active page
    document.querySelectorAll(".page").forEach(pageEl => {
        const isCurrent = pageEl.id === activeAnimPageId;
        pageEl.querySelectorAll(".lottie-slot[data-lottie]").forEach(slot => {
            const inst = lottieInstances.get(slot.id);
            if (isCurrent) {
                if (!inst) {
                    initLottieSlot(slot, {
                        loop: true,
                        autoplay: !reduced,
                        oneShotStopOnEnd: slot.id === "lottiePlannerWalker"
                    });
                } else if (!reduced && slot.dataset.walkFinished !== "true") {
                    inst.play();
                }
            } else if (inst) {
                inst.pause();
            }
        });
    });

    if (activeAnimPageId === "planner") {
        replayPlannerWalker();
    }
    if (activeAnimPageId === "transport") {
        syncTransportAnimationBanner(transportModeSelect?.value || "all");
    }
}

function updateWeatherAnimation(weatherCode) {
    const stage = document.getElementById("weatherAnimStage");
    const slot = document.getElementById("lottieWeatherAnim");
    const label = document.getElementById("weatherStageLabel");
    if (!stage || !slot) return;

    let mode = "sunny";
    let animFile = "animations/weather-sunny.json";
    let modeText = "Sunny & Clear Sky";

    if ([71, 73, 75, 77, 85, 86].includes(weatherCode)) {
        mode = "snowy";
        animFile = "animations/weather-snowy.json";
        modeText = "Snowfall Conditions";
    } else if ([51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99].includes(weatherCode)) {
        mode = "rainy";
        animFile = "animations/weather-rainy.json";
        modeText = "Rainy & Shower Conditions";
    } else if ([2, 3, 45, 48].includes(weatherCode)) {
        mode = "cloudy";
        animFile = "animations/weather-cloudy.json";
        modeText = "Cloudy & Drifting Sky";
    }

    stage.classList.remove("weather-mode-sunny", "weather-mode-cloudy", "weather-mode-rainy", "weather-mode-snowy");
    stage.classList.add(`weather-mode-${mode}`);
    if (label) label.textContent = modeText;

    if (slot.dataset.lottie !== animFile) {
        slot.dataset.lottie = animFile;
        const oldInst = lottieInstances.get(slot.id);
        if (oldInst && typeof oldInst.destroy === "function") {
            oldInst.destroy();
        }
        lottieInstances.delete(slot.id);
        lottieLoadAttempted.delete(slot.id);
        initLottieSlot(slot, { loop: true, autoplay: !prefersReducedMotion() && activeAnimPageId === "weather" });
    }
}

function syncTransportAnimationBanner(mode) {
    const banner = document.getElementById("transportAnimBanner");
    if (!banner) return;

    const sceneMap = {
        flight: `
            <div class="anim-scene-card scene-flight">
                <div class="scene-clouds"></div>
                <div class="flight-takeoff-mover">
                    <div class="lottie-slot" id="lottieTransportDynamic" data-lottie="animations/airplane-flight.json" data-fallback="plane"></div>
                </div>
                <span class="scene-caption">Flight Availability Search</span>
            </div>
        `,
        train: `
            <div class="anim-scene-card scene-train">
                <div class="rail-scenery"></div>
                <div class="train-track-mover">
                    <div class="lottie-slot" id="lottieTransportDynamic" data-lottie="animations/passenger-train.json" data-fallback="train"></div>
                </div>
                <div class="railway-track"></div>
                <span class="scene-caption">Train Availability Search</span>
            </div>
        `,
        bus: `
            <div class="anim-scene-card scene-bus">
                <div class="bus-scenery"></div>
                <div class="bus-road-mover">
                    <div class="lottie-slot" id="lottieTransportDynamic" data-lottie="animations/tourist-bus.json" data-fallback="bus"></div>
                </div>
                <div class="asphalt-road"></div>
                <span class="scene-caption">Bus Availability Search</span>
            </div>
        `
    };

    const existingDyn = lottieInstances.get("lottieTransportDynamic");
    if (existingDyn && typeof existingDyn.destroy === "function") {
        existingDyn.destroy();
    }
    lottieInstances.delete("lottieTransportDynamic");
    lottieLoadAttempted.delete("lottieTransportDynamic");

    if (mode === "all") {
        banner.classList.add("hidden");
        banner.innerHTML = "";
        return;
    }

    const markup = sceneMap[mode];
    if (!markup) return;
    banner.innerHTML = markup;
    banner.classList.remove("hidden");
    const dynSlot = document.getElementById("lottieTransportDynamic");
    if (dynSlot) {
        initLottieSlot(dynSlot, { loop: true, autoplay: !prefersReducedMotion() });
    }
}

// Stop Trip Planner character walking animation cleanly once it arrives at the rest pin
const plannerWalkerMoverEl = document.getElementById("plannerWalkerMover");
if (plannerWalkerMoverEl) {
    plannerWalkerMoverEl.addEventListener("animationend", () => {
        const walkerSlot = document.getElementById("lottiePlannerWalker");
        if (walkerSlot) walkerSlot.dataset.walkFinished = "true";
        const inst = lottieInstances.get("lottiePlannerWalker");
        if (inst) {
            inst.goToAndStop(0, true);
        }
    });
}

// Pause all Lottie animations when browser tab is hidden
document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
        lottieInstances.forEach(inst => inst.pause());
    } else {
        activatePageAnimations(activeAnimPageId);
    }
});

// Initialize animations only for the initial visible Home page
activatePageAnimations("home");
