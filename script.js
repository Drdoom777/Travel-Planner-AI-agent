// ======================================
// WANDERWISE - PAGE NAVIGATION
// ======================================

function showPage(pageId) {
    document.querySelectorAll(".page").forEach(page => {
        page.classList.remove("active");
    });

    const selectedPage = document.getElementById(pageId);

    if (selectedPage) {
        selectedPage.classList.add("active");
    }

    window.scrollTo({ top: 0, behavior: "smooth" });

    // Fix Leaflet map size when its page becomes visible
    if (pageId === "route" && window.wanderWiseMap) {
        setTimeout(() => window.wanderWiseMap.invalidateSize(), 200);
    }
}

document.querySelectorAll("[data-page]").forEach(link => {
    link.addEventListener("click", function(event) {
        event.preventDefault();
        showPage(this.dataset.page);
    });
});


// ======================================
// TRAVEL PLANNER
// ======================================

const form = document.getElementById("travelForm");

if (form) {
    form.addEventListener("submit", async function(event) {
        event.preventDefault();

        const origin = document.getElementById("origin").value.trim();
        const destination = document.getElementById("destination").value.trim();
        const budget = Number(document.getElementById("budget").value);
        const days = Number(document.getElementById("days").value);

        if (!origin || !destination || budget <= 0 || days <= 0) {
            alert("Please enter valid travel details!");
            return;
        }

        const tripResults = document.getElementById("tripResults");
        const weatherResults = document.getElementById("weatherResults");
        const routeResults = document.getElementById("routeResults");
        const bookingResults = document.getElementById("bookingResults");

        showPage("trip");

        tripResults.innerHTML = "<h2>🌍 Planning your adventure...</h2><p>Please wait while we find your route and weather.</p>";

        weatherResults.innerHTML = "<p>Loading destination weather...</p>";
        routeResults.innerHTML = "<p>Calculating your driving route...</p>";
        bookingResults.innerHTML = "<p>Preparing your booking links...</p>";

        try {
            // LOCATION SEARCH
            async function getCoordinates(place) {
                const url =
                    "https://nominatim.openstreetmap.org/search?format=json&limit=1&q=" +
                    encodeURIComponent(place);

                const response = await fetch(url);

                if (!response.ok) {
                    throw new Error("Location search failed.");
                }

                const data = await response.json();

                if (!data.length) {
                    throw new Error("Location not found: " + place);
                }

                return {
                    lat: Number(data[0].lat),
                    lon: Number(data[0].lon)
                };
            }

            const start = await getCoordinates(origin);

            await new Promise(resolve => setTimeout(resolve, 1100));

            const end = await getCoordinates(destination);

            const safe = value => String(value).replace(/[&<>"']/g, char => ({
                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                '"': "&quot;",
                "'": "&#39;"
            })[char]);

            // ======================================
            // WEATHER
            // ======================================

            try {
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

                function getWeatherDescription(code) {
                    if (code === 0) return "☀️ Clear Sky";
                    if ([1, 2].includes(code)) return "🌤 Partly Cloudy";
                    if (code === 3) return "☁️ Overcast";
                    if ([45, 48].includes(code)) return "🌫 Foggy";
                    if ([51, 53, 55].includes(code)) return "🌦 Drizzle";
                    if ([61, 63, 65, 80, 81, 82].includes(code)) return "🌧 Rainy";
                    if ([71, 73, 75, 77, 85, 86].includes(code)) return "❄️ Snow";
                    if ([95, 96, 99].includes(code)) return "⛈ Thunderstorm";
                    return "Weather information";
                }

                let forecastHTML = "";

                for (let i = 0; i < daily.time.length; i++) {
                    forecastHTML += `
                        <div class="feature-card">
                            <h3>${daily.time[i]}</h3>
                            <p>${getWeatherDescription(daily.weather_code[i])}</p>
                            <p>Max: ${daily.temperature_2m_max[i]}°C</p>
                            <p>Min: ${daily.temperature_2m_min[i]}°C</p>
                            <p>Rain chance: ${daily.precipitation_probability_max[i] ?? "N/A"}%</p>
                        </div>
                    `;
                }

                weatherResults.innerHTML = `
                    <div class="weather-card">
                        <h2>🌤 Weather in ${safe(destination)}</h2>
                        <h1>${current.temperature_2m}°C</h1>
                        <h3>${getWeatherDescription(current.weather_code)}</h3>
                        <p>Feels like: ${current.apparent_temperature}°C</p>
                        <p>Humidity: ${current.relative_humidity_2m}%</p>
                        <p>Wind: ${current.wind_speed_10m} km/h</p>
                        <p>Precipitation: ${current.precipitation} mm</p>
                        <h3>📅 7-Day Forecast</h3>
                        <div class="feature-grid">${forecastHTML}</div>
                        <small>Weather data: Open-Meteo</small>
                    </div>
                `;
            } catch (weatherError) {
                weatherResults.innerHTML =
                    "<p>Weather information is temporarily unavailable.</p>";
            }

            // ======================================
            // DRIVING ROUTE
            // ======================================

            const routeURL =
                `https://router.project-osrm.org/route/v1/driving/` +
                `${start.lon},${start.lat};${end.lon},${end.lat}` +
                "?overview=full&geometries=geojson";

            const routeResponse = await fetch(routeURL);

            if (!routeResponse.ok) {
                throw new Error("Could not calculate driving route.");
            }

            const routeData = await routeResponse.json();

            if (routeData.code !== "Ok" || !routeData.routes.length) {
                throw new Error("No driving route was found.");
            }

            const route = routeData.routes[0];

            const distance = (route.distance / 1000).toFixed(1);
            const duration = (route.duration / 3600).toFixed(1);

            // ======================================
            // TRIP ITINERARY
            // ======================================

            const dailyBudget = Math.round(budget / days);

            let itinerary = "";

            for (let i = 1; i <= days; i++) {
                itinerary += `
                    <div class="feature-card">
                        <h3>📅 Day ${i}</h3>
                        <p>🌅 Morning: Explore local attractions.</p>
                        <p>🍽 Afternoon: Enjoy local food and sightseeing.</p>
                        <p>🌆 Evening: Discover local markets.</p>
                        <p>💰 Daily budget: ₹${dailyBudget.toLocaleString("en-IN")}</p>
                    </div>
                `;
            }

            tripResults.innerHTML = `
                <h2>🌍 Your ${days}-Day Trip to ${safe(destination)}</h2>
                <h3>💰 Budget Summary</h3>
                <p>Total budget: ₹${budget.toLocaleString("en-IN")}</p>
                <p>Daily budget: ₹${dailyBudget.toLocaleString("en-IN")}</p>
                <h3>📅 Your Itinerary</h3>
                <div class="feature-grid">${itinerary}</div>
                <button onclick="showPage('weather')">Check Destination Weather 🌤</button>
                <button onclick="showPage('route')">View Driving Route 🗺️</button>
                <button onclick="showPage('booking')">Flights & Hotels ✈️</button>
            `;

            // ======================================
            // ROUTE PAGE
            // ======================================

            routeResults.innerHTML = `
                <h2>🗺️ Your Driving Route</h2>
                <p><strong>From:</strong> ${safe(origin)}</p>
                <p><strong>To:</strong> ${safe(destination)}</p>
                <p><strong>Distance:</strong> ${distance} km</p>
                <p><strong>Estimated driving time:</strong> ${duration} hours</p>
                <div id="routeMap"></div>
                <p>Route data: OpenStreetMap / OSRM</p>
            `;

            // ======================================
            // FLIGHTS AND HOTELS
            // ======================================

            const mapsLink =
                `https://www.google.com/maps/dir/?api=1&origin=${encodeURIComponent(origin)}&destination=${encodeURIComponent(destination)}`;

            const flightLink =
                `https://www.google.com/travel/flights?q=${encodeURIComponent("Flights from " + origin + " to " + destination)}`;

            const hotelLink =
                `https://www.booking.com/searchresults.html?ss=${encodeURIComponent(destination)}`;

            bookingResults.innerHTML = `
    <h2>✈️ Flights, Hotels & Train Booking</h2>

    <div class="feature-grid">

        <div class="feature-card">
            <h3>✈️ Book Flights</h3>
            <p>Search flights from ${safe(origin)} to ${safe(destination)}.</p>
            <a href="${flightLink}" target="_blank" rel="noopener">
                Search Flights →
            </a>
        </div>

        <div class="feature-card">
            <h3>🏨 Book Hotels</h3>
            <p>Find hotels and accommodation in ${safe(destination)}.</p>
            <a href="${hotelLink}" target="_blank" rel="noopener">
                Find Hotels →
            </a>
        </div>

        <div class="feature-card">
            <h3>🚆 Book Train Tickets</h3>
            <p>Search Indian Railways trains and reserve your seats.</p>

            <label>From Station / City</label>
            <input id="trainFrom" value="${safe(origin)}"
                   placeholder="Enter starting station">

            <label>To Station / City</label>
            <input id="trainTo" value="${safe(destination)}"
                   placeholder="Enter destination station">

            <label>Journey Date</label>
            <input type="date" id="trainDate">

            <button type="button" onclick="searchTrains()">
                Search Trains 🚆
            </button>
        </div>

    </div>

    <div id="trainMessage"></div>

    <p>
        <a href="${mapsLink}" target="_blank" rel="noopener">
            Open Driving Route in Google Maps
        </a>
    </p>
`;

            // ======================================
            // CREATE MAP
            // ======================================

            if (typeof L !== "undefined") {
                showPage("route");

                if (window.wanderWiseMap) {
                    window.wanderWiseMap.remove();
                    window.wanderWiseMap = null;
                }

                window.wanderWiseMap = L.map("routeMap");

                L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
                    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                }).addTo(window.wanderWiseMap);

                const coordinates = route.geometry.coordinates.map(point => [
                    point[1],
                    point[0]
                ]);

                const routeLine = L.polyline(coordinates, {
                    color: "#42e8d5",
                    weight: 6
                }).addTo(window.wanderWiseMap);

                L.marker([start.lat, start.lon])
                    .addTo(window.wanderWiseMap)
                    .bindPopup("Starting point: " + safe(origin));

                L.marker([end.lat, end.lon])
                    .addTo(window.wanderWiseMap)
                    .bindPopup("Destination: " + safe(destination));

                window.wanderWiseMap.fitBounds(routeLine.getBounds(), {
                    padding: [30, 30]
                });

                setTimeout(() => window.wanderWiseMap.invalidateSize(), 300);
            } else {
                routeResults.innerHTML +=
                    "<p>Map library did not load. Please check your internet connection.</p>";
            }

        } catch (error) {
            tripResults.innerHTML = `
                <h2>Unable to plan your trip</h2>
                <p>${error.message}</p>
                <p>Please check your location names and internet connection, then try again.</p>
            `;

            showPage("trip");
        }
    });
}
function searchTrains() {
    const from = document.getElementById("trainFrom").value.trim();
    const to = document.getElementById("trainTo").value.trim();
    const date = document.getElementById("trainDate").value;

    if (!from || !to || !date) {
        alert("Please enter your starting station, destination and journey date.");
        return;
    }

    const selectedDate = new Date(date + "T00:00:00");

    if (selectedDate < new Date(new Date().toDateString())) {
        alert("Please select a future journey date.");
        return;
    }

    const message = document.getElementById("trainMessage");

    message.innerHTML = `
        <div class="weather-card">
            <h3>🚆 Ready to book your train!</h3>
            <p>From: ${from}</p>
            <p>To: ${to}</p>
            <p>Date: ${date}</p>
            <p>
                Continue to the official Indian Railways booking website:
            </p>
            <a href="https://www.irctc.co.in/nget/train-search"
               target="_blank" rel="noopener">
                Book Train Tickets on IRCTC →
            </a>
        </div>
    `;
}