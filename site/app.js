/* Church Finder, static edition (for GitHub Pages).

   Everything the Flask app (app.py, scheduling.py, weeks.py, geo.py, routing.py, geocoding.py)
   did on the server happens here in the browser instead: the church list comes from
   churches.json, and the page state lives in the address bar exactly as before (?lat=&lng=,
   ?q=, &language=, &when=, &church_name=, &more=1, &radius=), so old links keep working.
   Each filter change reloads the page with new parameters, like the server version did.
*/
(function () {
  "use strict";

  var DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var LANGUAGES = ["English", "Tamil", "Mandarin", "Bahasa Malaysia", "Burmese", "Iban", "Nepali", "Urdu", "Cantonese", "Filipino", "Kadazan"];
  var WHEN_OPTIONS = ["today", "any"].concat(DAYS);
  var TOP_COUNT = 3; // churches shown once a location is known
  var MORE_COUNT = 10; // churches shown after pressing "Show more"
  var RADIUS_OPTIONS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]; // km; 10 km is the largest
  var ROAD_CANDIDATES = 10; // nearest-by-straight-line churches considered when ranking by road
  var MAX_WEEKS_AHEAD = 26; // a "5th Sunday only" Mass can be months away
  var DAY_MS = 86400000;
  // Malaysia is UTC+8 all year (no daylight saving), so Mass times are read as UTC+8.
  var KL_OFFSET_MS = 8 * 3600000;
  var AREA_PATTERN = /\b\d{5}\s+([A-Za-z][A-Za-z .]*?)(?:,|$)/;

  var OSRM_URL = "https://router.project-osrm.org";
  var OSRM_TIMEOUT_MS = 4000;
  var MAX_DESTINATIONS = 90; // the public OSRM server refuses much larger tables
  var NOMINATIM_URL = "https://nominatim.openstreetmap.org/search";
  var NOMINATIM_TIMEOUT_MS = 5000;

  // Tests can switch routing off (window.CHURCH_FINDER_NO_ROUTING = true) to compare results.
  function routingEnabled() {
    return !window.CHURCH_FINDER_NO_ROUTING;
  }

  // ---------- small helpers ----------

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function pad2(n) {
    return (n < 10 ? "0" : "") + n;
  }

  function parseNumber(value) {
    if (value == null || String(value).trim() === "") return null;
    var n = Number(value);
    return isFinite(n) ? n : null;
  }

  function parseInteger(value) {
    return value != null && /^\s*-?\d+\s*$/.test(value) ? parseInt(value, 10) : null;
  }

  // Lower-case and strip punctuation, so "st josephs" finds "St. Joseph's".
  function searchKey(value) {
    return (value || "").toLowerCase().replace(/[^\p{L}\p{N}_\s]/gu, "").split(/\s+/).filter(Boolean).join(" ");
  }

  // True when every word typed appears in the church's name or address.
  function matchesNameQuery(church, query) {
    var words = searchKey(query).split(" ").filter(Boolean);
    var haystack = searchKey(church.name + " " + (church.address || ""));
    return words.every(function (w) { return haystack.indexOf(w) !== -1; });
  }

  function haversineKm(lat1, lon1, lat2, lon2) {
    var rad = Math.PI / 180;
    var dLat = (lat2 - lat1) * rad;
    var dLon = (lon2 - lon1) * rad;
    var a = Math.pow(Math.sin(dLat / 2), 2) + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.pow(Math.sin(dLon / 2), 2);
    return 2 * 6371.0 * Math.asin(Math.sqrt(a));
  }

  function storageGet(key) {
    try { var raw = window.sessionStorage.getItem(key); return raw ? JSON.parse(raw) : null; } catch (e) { return null; }
  }

  function storageSet(key, value) {
    try { window.sessionStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* private mode etc. */ }
  }

  function fetchJson(url, timeoutMs) {
    var controller = "AbortController" in window ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, timeoutMs) : null;
    return fetch(url, controller ? { signal: controller.signal } : {}).then(function (resp) {
      if (timer) clearTimeout(timer);
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      return resp.json();
    }, function (err) {
      if (timer) clearTimeout(timer);
      throw err;
    });
  }

  // ---------- times (all in Malaysian wall-clock time, held as "UTC" milliseconds) ----------

  function nowLocal() {
    return Date.now() + KL_OFFSET_MS;
  }

  function dayStart(ms) {
    var d = new Date(ms);
    return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
  }

  function atTime(dayMs, hhmm) {
    var parts = hhmm.split(":");
    return dayMs + (parseInt(parts[0], 10) * 60 + parseInt(parts[1], 10)) * 60000;
  }

  function formatClock(hhmm) {
    var parts = hhmm.split(":");
    var h = parseInt(parts[0], 10);
    return (h % 12 || 12) + ":" + parts[1].slice(0, 2) + " " + (h < 12 ? "AM" : "PM");
  }

  function nthInMonth(dayMs) {
    return Math.floor((new Date(dayMs).getUTCDate() - 1) / 7) + 1;
  }

  // "1,3" -> {1: true, 3: true}; empty -> null (meaning every week).
  function parseWeeks(weeks) {
    if (!weeks) return null;
    var allowed = null;
    String(weeks).split(",").forEach(function (part) {
      part = part.trim();
      if (/^\d+$/.test(part)) {
        var n = parseInt(part, 10);
        if (n >= 1 && n <= 5) { allowed = allowed || {}; allowed[n] = true; }
      }
    });
    return allowed;
  }

  function runsOn(timing, dayMs) {
    var allowed = parseWeeks(timing.weeks);
    return !allowed || !!allowed[nthInMonth(dayMs)];
  }

  function occurrenceFor(timing, now, when) {
    if (timing.date) {
      var p = timing.date.split("-");
      var occ = atTime(Date.UTC(+p[0], +p[1] - 1, +p[2]), timing.time);
      if (when === "today") {
        if (dayStart(occ) !== dayStart(now)) return null;
      } else if (when !== "any") {
        if (DAYS[new Date(occ).getUTCDay()] !== when) return null;
      }
      return occ >= now ? occ : null;
    }

    var dayIndex = DAYS.indexOf(timing.day_of_week);
    var todayIndex = new Date(now).getUTCDay();
    var today = dayStart(now);
    if (dayIndex < 0) return null;

    if (when === "today") {
      if (dayIndex !== todayIndex) return null;
      var todayOcc = atTime(today, timing.time);
      if (todayOcc < now || !runsOn(timing, today)) return null;
      return todayOcc;
    }

    if (when !== "any" && timing.day_of_week !== when) return null;

    var candidate = today + ((dayIndex - todayIndex + 7) % 7) * DAY_MS;
    for (var i = 0; i < MAX_WEEKS_AHEAD; i++) {
      var o = atTime(candidate, timing.time);
      if (o >= now && runsOn(timing, candidate)) return o;
      candidate += 7 * DAY_MS;
    }
    return null;
  }

  function nextMass(timings, now, language, when) {
    var wanted = language ? language.toLowerCase() : null;
    var best = null;
    timings.forEach(function (t) {
      if (wanted && t.language.toLowerCase() !== wanted) return;
      var occ = occurrenceFor(t, now, when);
      if (occ !== null && (best === null || occ < best.at)) best = { at: occ, timing: t };
    });
    return best;
  }

  function formatRelative(occ, now) {
    var deltaDays = Math.round((dayStart(occ) - dayStart(now)) / DAY_MS);
    var d = new Date(occ);
    var dayLabel;
    if (deltaDays === 0) dayLabel = "Today";
    else if (deltaDays === 1) dayLabel = "Tomorrow";
    else dayLabel = DAYS[d.getUTCDay()] + ", " + pad2(d.getUTCDate()) + " " + MONTHS[d.getUTCMonth()];
    return dayLabel + " at " + formatClock(pad2(d.getUTCHours()) + ":" + pad2(d.getUTCMinutes()));
  }

  function countdownIso(occ) {
    return new Date(occ).toISOString().replace("Z", "+08:00");
  }

  function weeklySchedule(timings) {
    var sorted = timings.slice().sort(function (a, b) {
      var da = DAYS.indexOf(a.day_of_week), db = DAYS.indexOf(b.day_of_week);
      if (da !== db) return da - db;
      var dateA = a.date || "", dateB = b.date || "";
      if (dateA !== dateB) return dateA < dateB ? -1 : 1;
      return a.time < b.time ? -1 : a.time > b.time ? 1 : 0;
    });
    var grouped = {};
    sorted.forEach(function (t) { (grouped[t.day_of_week] = grouped[t.day_of_week] || []).push(t); });
    return DAYS.filter(function (d) { return grouped[d]; }).map(function (d) { return [d, grouped[d]]; });
  }

  // ---------- places ----------

  // Map each town found in church addresses to the average position of its churches.
  function areaCentroids(churches) {
    var points = {};
    var order = [];
    churches.forEach(function (c) {
      if (!c.address) return;
      var m = AREA_PATTERN.exec(c.address);
      if (!m) return;
      var area = m[1].trim();
      if (!points[area]) { points[area] = []; order.push(area); }
      points[area].push([c.latitude, c.longitude]);
    });
    var centroids = {};
    order.forEach(function (area) {
      var pts = points[area];
      var lat = 0, lng = 0;
      pts.forEach(function (p) { lat += p[0]; lng += p[1]; });
      centroids[area] = [lat / pts.length, lng / pts.length];
    });
    return { byName: centroids, order: order };
  }

  function localAreaCoords(query, centroids) {
    var wanted = query.toLowerCase().split(/\s+/).filter(Boolean).join(" ");
    for (var i = 0; i < centroids.order.length; i++) {
      var area = centroids.order[i];
      if (area.toLowerCase() === wanted) return centroids.byName[area];
    }
    return null;
  }

  // Resolves to [lat, lng], or null when the place can't be found. Rejects when the
  // service itself fails, so "no such place" and "try again later" read differently.
  function geocode(query) {
    var key = "geocode:" + query.toLowerCase().split(/\s+/).filter(Boolean).join(" ");
    var cached = storageGet(key);
    if (cached) return Promise.resolve(cached.coords);
    var url = NOMINATIM_URL + "?" + new URLSearchParams({ q: query, format: "json", limit: "1", countrycodes: "my" }).toString();
    return fetchJson(url, NOMINATIM_TIMEOUT_MS).then(function (results) {
      var coords = null;
      if (results && results.length) {
        var lat = parseFloat(results[0].lat), lon = parseFloat(results[0].lon);
        if (isFinite(lat) && isFinite(lon)) coords = [lat, lon];
      }
      if (coords) storageSet(key, { coords: coords });
      return coords;
    });
  }

  // Road distances in km from origin to each destination, or null if routing is unavailable.
  // Any failure resolves to null so callers fall back to the straight-line distance.
  function drivingDistancesKm(origin, destinations) {
    if (!routingEnabled() || !destinations.length || destinations.length > MAX_DESTINATIONS) {
      return Promise.resolve(null);
    }
    var key = "road:" + origin[0].toFixed(3) + "," + origin[1].toFixed(3) + ":" +
      destinations.map(function (d) { return d[0].toFixed(5) + "," + d[1].toFixed(5); }).join(";");
    var cached = storageGet(key);
    if (cached) return Promise.resolve(cached);
    var coords = [origin].concat(destinations).map(function (p) { return p[1] + "," + p[0]; }).join(";");
    var dests = destinations.map(function (_, i) { return i + 1; }).join(";");
    var url = OSRM_URL + "/table/v1/driving/" + coords + "?sources=0&destinations=" + dests + "&annotations=distance";
    return fetchJson(url, OSRM_TIMEOUT_MS).then(function (payload) {
      if (!payload || payload.code !== "Ok") return null;
      var row = payload.distances && payload.distances[0];
      if (!row || row.length !== destinations.length) return null;
      var km = row.map(function (m) { return m == null ? null : m / 1000; });
      storageSet(key, km);
      return km;
    }).catch(function () { return null; });
  }

  // Keep the churches within radiusKm by road from centre, nearest first. A road is never
  // shorter than the straight line, so churches beyond the radius in a straight line are
  // dropped before asking the routing server. If routing is down, the straight line decides.
  function churchesWithinRadius(results, centre, radiusKm, fromUser) {
    var candidates = results.filter(function (r) { return r.orderKm <= radiusKm; }).slice(0, MAX_DESTINATIONS);
    var ask = candidates.length
      ? drivingDistancesKm(centre, candidates.map(function (r) { return [r.church.latitude, r.church.longitude]; }))
      : Promise.resolve(null);
    return ask.then(function (roadKm) {
      var kept = [];
      candidates.forEach(function (r, i) {
        var km = roadKm ? roadKm[i] : null;
        if (km != null && fromUser) { r.distanceKm = km; r.distanceKind = "drive"; }
        var reach = km != null ? km : r.orderKm;
        if (reach <= radiusKm) { r.reachKm = reach; kept.push(r); }
      });
      kept.sort(function (a, b) { return a.reachKm - b.reachKm; });
      return kept;
    });
  }

  // ---------- the search itself (what app.py's nearby() did) ----------

  function readState(search) {
    var params = new URLSearchParams(search);
    var when = (params.get("when") || "any").trim();
    if (WHEN_OPTIONS.indexOf(when) === -1) when = "any";
    var radius = parseInteger(params.get("radius"));
    if (RADIUS_OPTIONS.indexOf(radius) === -1) radius = null;
    return {
      lat: parseNumber(params.get("lat")),
      lng: parseNumber(params.get("lng")),
      placeQuery: (params.get("q") || "").trim(),
      userLat: parseNumber(params.get("ulat")),
      userLng: parseNumber(params.get("ulng")),
      showMore: params.get("more") === "1",
      radius: radius,
      language: (params.get("language") || "").trim(),
      when: when,
      churchName: (params.get("church_name") || "").split(/\s+/).filter(Boolean).join(" ").slice(0, 100)
    };
  }

  function search(state, churches, now) {
    var lat = state.lat, lng = state.lng, placeQuery = state.placeQuery;
    var userPos;
    // Distances are only shown when measured from the user's own position, never from an
    // area's centre. During an area search the user's position travels separately
    // (ulat/ulng) and only affects the distance shown, not which churches are listed.
    if (placeQuery) {
      userPos = state.userLat != null && state.userLng != null ? [state.userLat, state.userLng] : null;
    } else {
      userPos = lat != null && lng != null ? [lat, lng] : null;
    }

    var centroids = areaCentroids(churches);
    var view = {
      state: state, userPos: userPos, centroids: centroids, geocodeError: null,
      churches: churches
    };

    var locating = Promise.resolve();
    if (lat == null && lng == null && placeQuery) {
      var local = localAreaCoords(placeQuery, centroids);
      locating = (local ? Promise.resolve(local) : geocode(placeQuery).then(function (coords) {
        if (!coords) view.geocodeError = "Couldn't find that place. Try a nearby town or postcode instead.";
        return coords;
      }, function () {
        view.geocodeError = "Area search is temporarily unavailable. Pick an area from the list, or use \"Use my location\".";
        return null;
      })).then(function (coords) {
        if (coords) { lat = coords[0]; lng = coords[1]; }
      });
    }

    return locating.then(function () {
      var hasLocation = lat != null && lng != null;
      view.lat = lat; view.lng = lng; view.hasLocation = hasLocation;
      var radius = hasLocation ? state.radius : null;
      var showMore = state.showMore;

      var list = churches;
      if (state.churchName) {
        // A full name picked from the list means exactly that church, even when its name is
        // part of another's.
        var exact = list.filter(function (c) { return searchKey(c.name) === searchKey(state.churchName); });
        list = exact.length ? exact : list.filter(function (c) { return matchesNameQuery(c, state.churchName); });
      }

      var results = [];
      list.forEach(function (c) {
        var next = nextMass(c.timings, now, state.language || null, state.when);
        if (!next) return;
        var distance = userPos ? haversineKm(userPos[0], userPos[1], c.latitude, c.longitude) : null;
        results.push({
          church: c,
          distanceKm: distance,
          distanceKind: distance != null ? "straight" : null,
          orderKm: hasLocation ? haversineKm(lat, lng, c.latitude, c.longitude) : null,
          nextAt: next.at,
          nextTiming: next.timing,
          nextLabel: formatRelative(next.at, now),
          countdownIso: countdownIso(next.at),
          schedule: weeklySchedule(c.timings)
        });
      });
      if (hasLocation) results.sort(function (a, b) { return a.orderKm - b.orderKm; });
      var totalCount = results.length;
      var limit = hasLocation ? (showMore ? MORE_COUNT : TOP_COUNT) : null;

      var finish;
      if (radius) {
        showMore = false;
        limit = null;
        finish = churchesWithinRadius(results, [lat, lng], radius, !placeQuery).then(function (kept) {
          totalCount = kept.length;
          // Already measured by road from the search point; an area search still shows each
          // church's distance from the user, who is somewhere else.
          if (placeQuery && userPos && kept.length) {
            return drivingDistancesKm(userPos, kept.map(function (r) { return [r.church.latitude, r.church.longitude]; })).then(function (roadKm) {
              if (roadKm) kept.forEach(function (r, i) { if (roadKm[i] != null) { r.distanceKm = roadKm[i]; r.distanceKind = "drive"; } });
              return kept;
            });
          }
          return kept;
        });
      } else if (userPos && results.length) {
        // Swap the straight-line figure for the road distance when routing answers; any failure
        // keeps the straight line. Straight-line order picks the candidates, then (when measuring
        // from the user, not an area) road distance decides the final order.
        var pool = limit == null ? results : results.slice(0, placeQuery ? limit : ROAD_CANDIDATES);
        finish = drivingDistancesKm(userPos, pool.map(function (r) { return [r.church.latitude, r.church.longitude]; })).then(function (roadKm) {
          if (roadKm) pool.forEach(function (r, i) { if (roadKm[i] != null) { r.distanceKm = roadKm[i]; r.distanceKind = "drive"; } });
          if (!placeQuery && roadKm) pool.sort(function (a, b) { return a.distanceKm - b.distanceKm; });
          return pool;
        });
      } else {
        finish = Promise.resolve(results);
      }

      return finish.then(function (final) {
        if (limit != null) final = final.slice(0, limit);
        view.results = final;
        view.totalCount = totalCount;
        view.showMore = showMore;
        view.selectedRadius = radius;
        return view;
      });
    });
  }

  // ---------- page ----------

  function pageUrl(pairs) {
    var params = new URLSearchParams();
    pairs.forEach(function (p) { if (p[1] != null && p[1] !== "") params.append(p[0], p[1]); });
    var qs = params.toString();
    return window.location.pathname + (qs ? "?" + qs : "");
  }

  function plural(n, word, many) {
    return n + " " + (n === 1 ? word : many);
  }

  function churchCard(r, showDistance) {
    var c = r.church;
    var destination = c.name + (c.address ? ", " + c.address : "");
    var dest = encodeURIComponent(destination);
    var html = '<section class="church-card"><div class="church-card-header"><h2>' + esc(c.name) + "</h2>";
    if (showDistance && r.distanceKm != null) {
      var drive = r.distanceKind === "drive";
      html += '<span class="distance-tag" title="' + (drive ? "Driving distance" : "Straight-line distance; the driving distance is longer") +
        '">&#128205;&#xFE0E; ' + r.distanceKm.toFixed(1) + " km" + (drive ? "" : " in a straight line") + "</span>";
    }
    html += "</div>";
    if (c.address) {
      html += '<a class="church-address" href="https://www.google.com/maps/dir/?api=1&amp;destination=' + dest + '" target="_blank" rel="noopener">' + esc(c.address) + "</a>";
    }
    html += '<div class="next-mass"><span class="next-mass-label">Next Mass</span><div class="next-mass-row">' +
      '<span class="next-mass-when">' + esc(r.nextLabel) + '</span><span class="countdown" data-mass-at="' + esc(r.countdownIso) + '"></span></div>' +
      '<div class="mass-tags"><span class="mass-tag">' + esc(r.nextTiming.mass_type) + '</span><span class="mass-tag">' + esc(r.nextTiming.language) + "</span></div>";
    if (r.nextTiming.notes) html += '<p class="notes">' + esc(r.nextTiming.notes) + "</p>";
    html += '</div><details class="full-schedule"><summary>Full weekly schedule</summary><div class="schedule-days">';
    r.schedule.forEach(function (entry) {
      html += '<div class="schedule-day"><h3>' + esc(entry[0]) + "</h3><ul>";
      entry[1].forEach(function (t) {
        html += '<li><span class="schedule-time">' + esc(formatClock(t.time)) + '</span><span class="schedule-detail">' +
          esc(t.mass_type) + " &middot; " + esc(t.language) + "</span>" +
          (t.notes ? '<span class="schedule-notes">' + esc(t.notes) + "</span>" : "") + "</li>";
      });
      html += "</ul></div>";
    });
    html += "</div></details>";
    if (c.website && /^https?:\/\//i.test(c.website)) {
      html += '<a class="church-website" href="' + esc(c.website) + '" target="_blank" rel="noopener">&#127760;&#xFE0E; Church website</a>';
    }
    html += '<p class="navigate-label">Navigate using:</p><div class="church-card-actions">' +
      '<a class="button" href="https://www.google.com/maps/dir/?api=1&amp;destination=' + dest + '" target="_blank" rel="noopener">&#10151;&#xFE0E; Google Maps</a>' +
      '<a class="button" href="https://waze.com/ul?q=' + dest + '&amp;navigate=yes" target="_blank" rel="noopener">&#10151;&#xFE0E; Waze</a>' +
      "</div></section>";
    return html;
  }

  function render(view, config) {
    var s = view.state;
    var showDistance = view.userPos != null;
    var placeQuery = s.placeQuery;
    var userLat = view.userPos && placeQuery ? view.userPos[0] : null;
    var userLng = view.userPos && placeQuery ? view.userPos[1] : null;
    var filtered = s.churchName || s.language || s.when !== "any";
    var n = view.results.length;
    var h = "";

    h += '<h1>Find churches near me</h1><p class="subtitle">See the closest Catholic churches and when their next Mass starts.</p>';
    h += '<button type="button" id="locate-btn" class="button button-block"><span class="btn-icon">&#128205;&#xFE0E;</span> Use my location</button>';
    h += '<p id="locate-status" class="locate-status" hidden></p>';
    h += '<p class="or-divider">Or search an area</p>';
    h += '<form class="place-search-form" method="get" action=""><div class="search-input-wrap">' +
      '<button type="submit" class="search-icon-btn" aria-label="Search">&#128269;</button>';
    if (view.userPos) h += '<input type="hidden" name="ulat" value="' + esc(view.userPos[0]) + '"><input type="hidden" name="ulng" value="' + esc(view.userPos[1]) + '">';
    h += '<input type="text" name="q" list="area-list" placeholder="e.g. Kuala Lumpur" value="' + esc(placeQuery) + '" autocomplete="off"><datalist id="area-list">';
    view.centroids.order.slice().sort().forEach(function (a) { h += '<option value="' + esc(a) + '">'; });
    h += "</datalist></div></form>";
    if (view.geocodeError) h += '<p class="flash flash-error">' + esc(view.geocodeError) + "</p>";

    h += '<form class="nearby-filters-form" method="get" action="">';
    if (view.lat != null) h += '<input type="hidden" name="lat" value="' + esc(view.lat) + '">';
    if (view.lng != null) h += '<input type="hidden" name="lng" value="' + esc(view.lng) + '">';
    if (placeQuery) h += '<input type="hidden" name="q" value="' + esc(placeQuery) + '">';
    if (userLat != null) h += '<input type="hidden" name="ulat" value="' + esc(userLat) + '"><input type="hidden" name="ulng" value="' + esc(userLng) + '">';
    if (view.showMore) h += '<input type="hidden" name="more" value="1">';

    h += '<div class="filter-row"><label class="filter-label" for="language-select">Language</label><select id="language-select" name="language"><option value="">Any language</option>';
    LANGUAGES.forEach(function (l) { h += '<option value="' + esc(l) + '"' + (s.language === l ? " selected" : "") + ">" + esc(l) + "</option>"; });
    h += "</select></div>";
    h += '<div class="filter-row"><label class="filter-label" for="when-select">When</label><select id="when-select" name="when">' +
      '<option value="any"' + (s.when === "any" ? " selected" : "") + ">Any day</option>" +
      '<option value="today"' + (s.when === "today" ? " selected" : "") + ">Today</option>";
    DAYS.forEach(function (d) { h += '<option value="' + d + '"' + (s.when === d ? " selected" : "") + ">" + d + "</option>"; });
    h += "</select></div>";
    // Shown on the home page too: with no location yet, choosing a distance asks the browser
    // for the user's location first, then lists the churches within it.
    h += '<div class="filter-row"><label class="filter-label" for="radius-select">Distance</label><select id="radius-select" name="radius">' +
      '<option value="">' + (view.hasLocation ? "Closest 3" : "Any distance") + "</option>";
    RADIUS_OPTIONS.forEach(function (km) { h += '<option value="' + km + '"' + (view.selectedRadius === km ? " selected" : "") + ">Within " + km + " km</option>"; });
    h += "</select></div>";
    h += '<div class="filter-row"><label class="filter-label" for="church-name-input">Church</label><div class="combo" id="church-combo">' +
      '<input type="text" id="church-name-input" name="church_name" value="' + esc(s.churchName) + '" placeholder="Any church" maxlength="100" autocomplete="off" enterkeyhint="search" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="church-listbox">' +
      '<ul class="combo-list" id="church-listbox" role="listbox" hidden>';
    view.churches.forEach(function (c) {
      h += '<li role="option" data-name="' + esc(c.name) + '" data-key="' + esc(searchKey(c.name + " " + (c.address || ""))) + '">' + esc(c.name) + "</li>";
    });
    h += "</ul></div></div></form>";

    h += '<div class="results-header-row"><h2>';
    if (view.selectedRadius) h += plural(n, "church", "churches") + " within " + view.selectedRadius + " km";
    else if (view.hasLocation) h += n + " closest " + (n === 1 ? "church" : "churches");
    else if (filtered) h += n + " matching " + (n === 1 ? "church" : "churches");
    else h += "All churches";
    h += "</h2></div>";
    if (placeQuery && view.hasLocation) {
      h += showDistance
        ? '<p class="area-hint">Showing the churches nearest ' + esc(placeQuery) + ". Distances are from your location.</p>"
        : '<p class="area-hint">Showing the churches nearest ' + esc(placeQuery) + ". Press <strong>Use my location</strong> to see how far each one is from you.</p>";
    }

    h += '<div id="list-view">';
    if (n) {
      view.results.forEach(function (r) { h += churchCard(r, showDistance); });
      if (view.hasLocation && !view.selectedRadius && view.totalCount > 3) {
        var base = [["lat", view.lat], ["lng", view.lng], ["ulat", userLat], ["ulng", userLng], ["q", placeQuery || null],
          ["language", s.language || null], ["when", s.when], ["church_name", s.churchName || null]];
        if (!view.showMore) {
          h += '<div class="nearby-toggle"><a class="button-outline" href="' + esc(pageUrl(base.concat([["more", "1"]]))) + '">Show more</a></div>';
        } else {
          h += '<div class="nearby-toggle"><a class="clear-link" href="' + esc(pageUrl(base)) + '">Show top 3</a></div>';
        }
      }
    } else {
      h += '<p class="empty-state">';
      if (view.selectedRadius) {
        h += "No churches within " + view.selectedRadius + " km" + (filtered ? " that match your filters" : "") + ".";
        if (view.selectedRadius < RADIUS_OPTIONS[RADIUS_OPTIONS.length - 1]) h += " Try a bigger distance.";
      } else if (filtered) {
        h += "No churches match your filters.";
      } else {
        h += "No churches have been added yet.";
      }
      h += "</p>";
    }
    h += "</div>";

    h += '<footer class="nearby-footer"><p>Schedules last updated ' + esc(config.schedulesUpdated || "") + "</p>";
    if (config.feedbackEmail) {
      h += '<a href="mailto:' + esc(config.feedbackEmail) + '?subject=Mass%20Finder%20-%20Incorrect%20timing">Spotted a wrong time? Let us know</a>';
    }
    h += "</footer>";
    // Put a line break between tags, as the server's template had, so inline items (tags,
    // times, buttons) keep the small gap a space gives them.
    return h.replace(/></g, ">\n<");
  }

  // ---------- behaviour (buttons, dropdowns, countdown, church picker) ----------

  function wire(view) {
    var s = view.state;
    var status = document.getElementById("locate-status");
    function showStatus(message) { status.hidden = false; status.textContent = message; }

    // Runs only when "Use my location" is pressed (or a distance is picked on the home page),
    // so opening the home page lists every church.
    function locate(radius, onFail) {
      if (!("geolocation" in navigator)) {
        showStatus("Your browser doesn't support location.");
        if (onFail) onFail();
        return;
      }
      showStatus("Getting your location...");
      navigator.geolocation.getCurrentPosition(function (position) {
        window.location.href = pageUrl([
          ["lat", position.coords.latitude], ["lng", position.coords.longitude],
          ["language", s.language || null], ["when", s.when !== "any" ? s.when : null],
          ["church_name", s.churchName || null], ["more", view.showMore ? "1" : null], ["radius", radius || null]
        ]);
      }, function () {
        showStatus("Couldn't get your location. Please allow location access and try again.");
        if (onFail) onFail();
      });
    }

    var radiusSelect = document.getElementById("radius-select");
    document.getElementById("locate-btn").addEventListener("click", function () { locate(radiusSelect.value); });
    radiusSelect.addEventListener("change", function () {
      if (view.hasLocation) radiusSelect.form.submit();
      else if (radiusSelect.value) locate(radiusSelect.value, function () { radiusSelect.value = ""; });
    });
    ["language-select", "when-select"].forEach(function (id) {
      var el = document.getElementById(id);
      el.addEventListener("change", function () { el.form.submit(); });
    });

    function updateCountdowns() {
      var now = new Date();
      document.querySelectorAll(".countdown[data-mass-at]").forEach(function (el) {
        var diffMs = new Date(el.getAttribute("data-mass-at")) - now;
        if (diffMs <= 0) { el.textContent = ""; return; }
        var totalMinutes = Math.round(diffMs / 60000);
        var hours = Math.floor(totalMinutes / 60);
        var minutes = totalMinutes % 60;
        el.textContent = hours > 0 ? "in " + hours + "h " + minutes + "m" : "in " + minutes + "m";
      });
    }
    updateCountdowns();
    setInterval(updateCountdowns, 60000);

    wireChurchPicker();
  }

  // Type to search by name or town, or pick from the list.
  function wireChurchPicker() {
    var input = document.getElementById("church-name-input");
    var list = document.getElementById("church-listbox");
    if (!input || !list) return;
    var form = input.form;
    var options = Array.prototype.slice.call(list.children);
    var active = -1;
    var submitting = false;

    function clean(text) {
      return text.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, "").split(/\s+/).filter(Boolean);
    }
    function visible() { return options.filter(function (o) { return !o.hidden; }); }
    function setActive(i) {
      var shown = visible();
      if (active >= 0 && options[active]) options[active].classList.remove("is-active");
      active = -1;
      if (i < 0 || i >= shown.length) { input.removeAttribute("aria-activedescendant"); return; }
      active = options.indexOf(shown[i]);
      shown[i].classList.add("is-active");
      shown[i].scrollIntoView({ block: "nearest" });
    }
    function open() { list.hidden = false; input.setAttribute("aria-expanded", "true"); }
    function close() { list.hidden = true; input.setAttribute("aria-expanded", "false"); setActive(-1); }
    function filter(query) {
      var words = clean(query);
      options.forEach(function (o) {
        var key = o.getAttribute("data-key");
        o.hidden = !words.every(function (w) { return key.indexOf(w) !== -1; });
      });
      list.classList.toggle("is-empty", visible().length === 0);
    }
    function submit() { if (submitting) return; submitting = true; form.submit(); }
    function choose(option) { input.value = option.getAttribute("data-name"); close(); submit(); }

    input.addEventListener("focus", function () { filter(""); open(); });
    input.addEventListener("click", function () { if (list.hidden) { filter(""); open(); } });
    input.addEventListener("input", function () { filter(input.value); open(); setActive(visible().length ? 0 : -1); });
    input.addEventListener("keydown", function (e) {
      var shown = visible();
      var at = shown.indexOf(options[active]);
      if (e.key === "ArrowDown") { e.preventDefault(); if (list.hidden) { filter(input.value); open(); } setActive(Math.min(at + 1, shown.length - 1)); }
      else if (e.key === "ArrowUp") { e.preventDefault(); setActive(Math.max(at - 1, 0)); }
      else if (e.key === "Enter") { e.preventDefault(); if (!list.hidden && at >= 0) choose(options[active]); else { close(); submit(); } }
      else if (e.key === "Escape") { close(); }
    });
    // mousedown (not click) so the input keeps focus and the choice isn't lost to a blur.
    list.addEventListener("mousedown", function (e) {
      var option = e.target.closest("li");
      if (option) { e.preventDefault(); choose(option); }
    });
    list.addEventListener("mousemove", function (e) {
      var option = e.target.closest("li");
      if (option && !option.classList.contains("is-active")) setActive(visible().indexOf(option));
    });
    input.addEventListener("blur", function () {
      close();
      // Typing a name and tabbing away searches for it.
      if (input.value !== input.defaultValue) submit();
    });
    document.addEventListener("mousedown", function (e) {
      if (!document.getElementById("church-combo").contains(e.target)) close();
    });
  }

  // ---------- start ----------

  function loadData() {
    return Promise.all([
      fetch("churches.json", { cache: "no-cache" }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      }),
      fetch("config.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : {}; }).catch(function () { return {}; })
    ]).then(function (both) {
      // Sorted by name, like the server's ORDER BY name.
      var churches = (both[0].churches || []).slice().sort(function (a, b) { return a.name < b.name ? -1 : a.name > b.name ? 1 : 0; });
      return { churches: churches, config: both[1] || {} };
    });
  }

  function start() {
    var app = document.getElementById("app");
    loadData().then(function (data) {
      var state = readState(window.location.search);
      return search(state, data.churches, nowLocal()).then(function (view) {
        app.innerHTML = render(view, data.config);
        wire(view);
      });
    }).catch(function () {
      var loading = document.getElementById("loading");
      if (loading) {
        loading.className = "flash flash-error";
        loading.textContent = "Couldn't load the church list. Please check your connection and refresh the page.";
      }
    });
  }

  // Exposed for testing in the browser console; the page itself doesn't use these.
  window.ChurchFinder = {
    readState: readState, search: search, render: render, nextMass: nextMass,
    formatRelative: formatRelative, searchKey: searchKey, loadData: loadData, nowLocal: nowLocal
  };

  if (document.getElementById("app")) start();
})();
