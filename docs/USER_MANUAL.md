# FreightTrack user manual

**Cross-Border Smart Freight Tracking & Visibility Platform**, a Tribhuvan University Master's project
(Bhaktapur Multiple Campus).

This manual follows the app menu by menu and explains what each screen is for and how to use it. It
is written for importers, clearing agents, administrators and drivers. It also covers anyone giving a
demonstration. Installation is covered in the [README](../README.md).

## Contents

1. [What FreightTrack does](#1-what-freighttrack-does)
2. [Signing in](#2-signing-in)
3. [The menu at a glance](#3-the-menu-at-a-glance)
4. [Dashboard](#4-dashboard)
5. [Shipment page](#5-shipment-page)
6. [New shipment](#6-new-shipment)
7. [Analytics](#7-analytics)
8. [Administration → Geofences](#8-administration--geofences)
9. [Administration → Devices](#9-administration--devices)
10. [Administration → Companies](#10-administration--companies)
11. [Administration → Users](#11-administration--users)
12. [Administration → Demo simulator](#12-administration--demo-simulator)
13. [Driver app (phone)](#13-driver-app-phone)
14. [Languages](#14-languages)
15. [Alerts reference](#15-alerts-reference)
16. [How tracking works behind the scenes](#16-how-tracking-works-behind-the-scenes)
17. [Giving a demo: a 10-minute script](#17-giving-a-demo-a-10-minute-script)
18. [Troubleshooting](#18-troubleshooting)

---

## 1. What FreightTrack does

FreightTrack shows Nepalese SME importers, exporters and clearing agents where their cargo is, live,
on the Nepal–China corridor. A truck's journey runs from Chinese hubs through the Rasuwagadhi (Kerung)
or Tatopani dry port and Nepal Customs, ending at Chobhar Dry Port in Kathmandu.

A tracker in the truck sends GPS positions. That tracker is a clip-on IoT device or the driver's
phone. For each position the system:

- removes GPS noise,
- places it on the road,
- checks which zone the truck is in,
- watches for problems (long stops, detours, the container door opening, a warm reefer),
- predicts the arrival time.

Everyone allowed to see the shipment gets the result on screen immediately.

| Corridor | Route | Demo shipment |
|---|---|---|
| Rasuwagadhi | Kerung → Rasuwagadhi dry port → Pasang Lhamu Highway → Kathmandu | `NPL-CN-2026`, solar inverters and batteries |
| Tatopani | Zhangmu → Tatopani dry port → Araniko Highway → Bhaktapur → Kathmandu | `NPL-CN-3051`, vaccines in a 2–8 °C reefer (cold chain) |

## 2. Signing in

Open **http://localhost:3000** (or the port you started the web app on). Sign in with your phone
number and password. Click one of the **Demo accounts** cards to fill in its phone number. All demo
accounts use the password `Freight@2026`.

![Sign-in page](images/manual/01-login.png)

| Role | Phone number | Name | What they see |
|---|---|---|---|
| Admin | `+9779800000000` | Platform Admin | All shipments and every admin page |
| SME owner (importer) | `+9779800000001` | Sita Shrestha | Kathmandu Demo Traders' shipments, staff and devices |
| Clearing agent | `+9779800000002` | Hari Prajapati | Shipments cleared by Bhaktapur Demo Clearing Agency |
| Driver | `+9779800000003` | Ram Bahadur Tamang | Driver app for `NPL-CN-2026` (device `TEST-PHONE-01`) |
| Driver | `+9779800000004` | Bikash Thapa | Driver app for `NPL-CN-3051` (device `TEST-REEFER-02`) |

Office users land on the **Dashboard**. Drivers land on the **Driver app**. A login lasts
60 minutes; after that the app asks you to sign in again. **Log out** sits at the bottom of the
menu.

## 3. The menu at a glance

The menu on the left shows only the pages your role may open.

| Menu item | Purpose | Admin | SME owner | Clearing agent |
|---|---|---|---|---|
| Dashboard | Overview of all your shipments and live alerts | ✓ | ✓ | ✓ |
| New shipment | Register a consignment with its trucks and tracker | ✓ | ✓ | ✓ |
| Analytics | Where trucks lose time: stop hotspots and customs dwell | ✓ | ✓ | ✓ |
| Administration → Geofences | Dry ports, customs yards, destinations, rest areas | edit | view | view |
| Administration → Devices | Register GPS trackers and driver phones | all | own company | own company |
| Administration → Companies | Importers, exporters, forwarders, clearing agents | edit | view | view |
| Administration → Users | User accounts and roles | everyone | own staff | – |
| Administration → Demo simulator | Virtual trucks for demos without GPS hardware | ✓ | – | – |

Drivers have no menu; they use the [Driver app](#13-driver-app-phone). The **EN / NE / ZH** buttons at
the bottom of the menu switch the language.

## 4. Dashboard

**Menu: Dashboard.** The Dashboard shows where everything is and whether anything is wrong, all on
one screen. It refreshes by itself.

![Dashboard](images/manual/02-dashboard.png)

**Figures at the top**

| Figure | Meaning |
|---|---|
| Active shipments | Shipments not yet delivered, with how many are in transit and at customs |
| Alerts (24 h) | Alerts raised in the last 24 hours |
| Devices reporting (1 h) | Trackers that sent a position in the last hour |
| Cold-chain shipments | Shipments with temperature monitoring, and how many are delivered |

**Shipments table**

1. Type in the search box to find shipments by tracking code (`NPL-CN-2026`), Pragyapan Patra number
   or cargo words. The table filters as you type.
2. Pick a status (Created, In transit, At customs, Delivered) in the drop-down to filter further.
3. A ❄ next to a tracking code marks a cold-chain shipment.
4. Click a tracking code to open its [shipment page](#5-shipment-page). Use **Previous / Next** to page
   through long lists.

**+ New shipment** (top right) opens the [New shipment](#6-new-shipment) form.

**Live alert feed** (right). New alerts for your shipments appear here the moment they happen. Each
entry shows the alert, its time and details, for example *11.5 °C* or *1,590 m* off the route. Click
**Route →** to jump to the shipment. A green **Live** dot means the live connection is open.

## 5. Shipment page

**Open it:** click any tracking code. This is the live view of one consignment.

![Shipment page during a trip](images/manual/03-shipment-live.png)

**Header.** The header shows the tracking code, the status badge, a ❄ cold-chain badge with its
allowed range, the cargo and the route. The **Live** dot (top right) turns green while positions are
streaming in.

**Live position (map)**

- Dashed grey line: the planned corridor.
- Blue line: the travelled path after cleaning (Kalman filter + snapping to the road).
- Pulsing blue marker: the truck's latest position.
- Coloured areas: geofences (dry ports and customs yards, destination, rest areas).
- Use **+ / −** or the mouse wheel to zoom, and drag to pan.
- Tick **Show raw GPS** to add orange dots for the positions exactly as the device sent them. The
  orange dots scatter and jump while the blue line stays on the road; that is the filter at work.

![Raw GPS compared with the filtered track](images/manual/03b-raw-gps.png)

**Timeline.** Every milestone and alert of this shipment, newest first, with the place and the details.
See [Alerts reference](#15-alerts-reference).

**ETA card**

| Field | Meaning |
|---|---|
| ETA | Time still to go and the expected arrival time, predicted by the XGBoost model from distance left, speed, road gradient, monsoon season and whether customs is still pending |
| Remaining | Kilometres left along the planned road |
| Speed / Altitude | From the latest filtered position |
| Temperature / Humidity | Cold-chain shipments only, with the allowed range |
| Last update · Battery | When the latest position arrived and the tracker's battery |

**↻ Recompute ETA** (office users) asks the model for a fresh prediction now.

**Status values**

| Status | Set when |
|---|---|
| Created | The shipment is registered; the truck is not moving yet |
| In transit | The truck is on the road (also when it leaves the origin or a customs yard) |
| At customs | The truck enters a customs yard or dry port zone |
| Delivered | The truck enters the destination zone; its leg ends automatically |

**Container temperature** (cold-chain shipments). A chart of the reefer temperature over the trip. The
allowed band is shaded and readings outside it are marked red. Open **Table** under the chart to read
the values.

![Cold-chain shipment with temperature chart](images/manual/04-shipment-cold-chain.png)

**Legs.** A shipment can change trucks, for example a Chinese truck to Rasuwagadhi (leg 1) and a
Nepalese truck onward to Kathmandu (leg 2). Each card shows the vehicle, the driver and their phone,
and the start and end times.

- **Start leg** records the departure. Positions from the leg's device count for this shipment only
  while the leg runs.
- **End leg** records the hand-over to the next truck.

**Update details** (office users)

- **Pragyapan Patra no.**: the customs declaration number, once lodged.
- **Override status**: corrects the status by hand. The zones normally set it automatically.
- Press **Save**.

**Demo simulator card** (admins only). Starts or stops a virtual truck on this shipment; see
[section 12](#12-administration--demo-simulator).

## 6. New shipment

**Menu: New shipment** (admins, SME owners, clearing agents).

![New shipment form](images/manual/05-new-shipment.png)

1. **Cargo**: enter a unique **Tracking code** (it is stored in capitals) and the **Cargo**
   description. Add the **Pragyapan Patra no.** if you already have it.
2. Pick the **Importer** and, optionally, the **Clearing agent**. SME owners always create shipments
   for their own company.
3. **Route**: choose the **Planned corridor**. The options are *Kerung → Rasuwagadhi → Pasang Lhamu
   Hwy → Kathmandu* and *Zhangmu → Tatopani → Araniko Hwy → Kathmandu*. Origin, destination and the
   destination coordinates fill in automatically. Adjust them if needed.
4. **Legs**: for each truck, enter the **Vehicle** plate, **Driver**, **Driver phone** and tracking
   **Device**. The driver phone links the leg to that driver's app login. Use **+ Add leg** for a
   truck change and **Remove** to delete one.
5. **Cold chain** (medicines, dairy, fresh food): tick **Enable cold-chain monitoring**. Then set
   **Min °C**, **Max °C** and, optionally, **Max humidity %**.
6. Press **Create**. You land on the new shipment's page with the status **Created**.

When the truck departs, press **Start leg** on the shipment page (or let the driver start tracking).
A device must be registered under [Devices](#9-administration--devices) before it can be chosen on a
leg.

## 7. Analytics

**Menu: Analytics.** This page studies past trips to find where trucks lose time. It needs trip
history. In a fresh demo, first generate a few past trips with the
[Demo simulator](#12-administration--demo-simulator).

![Analytics](images/manual/08-analytics.png)

**Stop hotspots (DBSCAN).** This section groups places where trucks repeatedly stop, using the
DBSCAN clustering algorithm.

- **✓ Sanctioned stop** (blue): inside a zone, such as a dry port or a rest area.
- **⚠ Unscheduled stop** (red): outside every zone. These are likely landslide sites, check-posts or
  traffic bottlenecks, and are the interesting ones for the bottleneck study.
- The table lists each hotspot's location, total **Dwell** time, **Stopped fixes** and the number of
  **Shipments** that stopped there.
- **Radius (m)** (default 150) and **Min. fixes** (default 5) control how close together, and how
  many, stopped positions form one hotspot. Raise the radius to merge nearby stops.

**Customs clearance dwell time.** This table shows how long trucks stay in each customs yard. For
each yard it gives completed visits, visits in progress, and the **Mean**, **Median**, **P90** and
**Max** hours. The bar compares yards. A P90 far above the median means some trucks wait much longer
than usual.

## 8. Administration → Geofences

**Menu: Administration → Geofences.** Geofences are the zones whose entry and exit drive milestones
and status changes. Admins create and change them. Other office users can view them.

![Geofences](images/manual/09-geofences.png)

**Create a zone**

1. Click the map where the zone's centre should be.
2. Enter a **Name**, choose the **Zone type** and set the **Radius (m)**.
3. Press **Create**.

**Manage zones.** In the list, click **Active / Inactive** to switch a zone on or off. Prefer this
to **Delete**: past alerts keep their link to an inactive zone.

| Zone type | Effect when a truck enters |
|---|---|
| Origin | Leaving it moves a *Created* shipment to *In transit* |
| Border port / Customs yard | Status becomes *At customs*; leaving it raises *Cleared customs* |
| Destination | Status becomes *Delivered* and the leg ends |
| Rest area | A sanctioned stop: no long-stop alert while inside |

Seeded zones: Rasuwagadhi Dry Port & Customs Yard, Tatopani (Larcha) Dry Port & Customs Yard,
Chobhar Dry Port (destination), and the **Bhaktapur Test Zone**. The test zone is a customs yard
near Kathmandu for trying the driver app locally.

## 9. Administration → Devices

**Menu: Administration → Devices.** Every tracker must be registered before it can be put on a
shipment leg.

![Devices](images/manual/10-devices.png)

1. Enter the **IMEI / app ID**: the IMEI of a clip-on tracker, or an ID for a driver's phone.
2. Choose the **Device type**: *IoT tracker* or *Driver phone*.
3. Admins also pick the owning company. Other users' devices always belong to their own company.
4. Press **Create**.

The list shows when each device was **Last seen**. Click **● Active** to deactivate a lost or stolen
device; the system then refuses its positions. Click again to reactivate it.

## 10. Administration → Companies

**Menu: Administration → Companies.** This is the directory of importers, exporters, forwarders and
clearing agents. A company must exist before its users and shipments can be created. Admins register
and edit companies; other office users can browse the directory.

![Companies](images/manual/11-companies.png)

To register one, enter the **Name** and the **PAN / VAT no.** (9 digits), choose the **Type** and
press **Create**.

## 11. Administration → Users

**Menu: Administration → Users** (admins and SME owners). Admins manage every account. SME owners add
and manage staff of their own company.

![Users](images/manual/12-users.png)

1. Enter **Full name**, **Phone number** (the login name) and a **Password**.
2. Choose the **Role**: Admin, SME owner, Clearing agent or Driver. SME owners cannot create admins.
3. Choose the **Company**. Drivers need none: the driver phone on a shipment leg gives them access to
   that trip.
4. Pick the preferred **Language** and press **Create**.

## 12. Administration → Demo simulator

**Menu: Administration → Demo simulator** (admins only). With the simulator you can show the whole
system without a GPS tracker. A virtual truck drives a shipment's planned route and sends GPS
positions through exactly the same processing as a real device. The map, status, alerts, ETA and the
live feed all behave as they would on a real trip.

![Demo simulator page](images/manual/13-demo-simulator.png)

**The page**

- **Simulations**: every simulated trip since the backend started. Each shows its progress, how many
  hours of trip are compressed into it, the alerts raised so far, and when the truck arrives.
- **Shipments to simulate**: the shipments you can drive. Click **Open and simulate →** to go to a
  shipment page with the simulator card.
- **Generate past trips**: pick a route under **Route of** and press **Generate past trip**. This
  creates a delivered `SIM-CN-…` shipment that ended two hours ago, with a customs hold and a
  landslide stop. Three to five past trips give the [Analytics](#7-analytics) page meaningful
  hotspots and customs dwell figures.

**Start a live trip** (on a shipment page, in the **🚚 Demo simulator** card)

1. Choose how long the whole trip should play: **2, 5, 10 or 20 minutes**.
2. Tick the events that should happen on the way. All of them are on by default.
3. Press **▶ Start simulated trip** and confirm. This restarts the shipment's current leg from the
   origin and clears its earlier track and alerts.
4. Watch the map, the Timeline and the progress bar. Press **■ Stop** at any time; start again to
   replay from the origin.

| Where on the route | Event (checkbox) | What appears |
|---|---|---|
| Start (customs yard) | Customs hold (3 h) | *At customs*, *Entered dry port / customs*, then *Cleared customs* |
| 25–30 % | Reefer warms up (cold chain only) | Temperature chart goes above 8 °C, *Temperature out of range* |
| 45 % | Landslide stop (3 h) | The truck stands still, then *Unscheduled long stop* |
| 60 % | Detour off the route | Blue line leaves the corridor by about 1.5 km, *Route deviation* |
| 70 % | Container door opened | *Container door opened* |
| Whole trip | GPS noise spikes | Visible with **Show raw GPS**; the filter rejects them |
| Destination | Arrival | *Arrived at destination*, status *Delivered* |

**About the fast clock.** An 8-hour trip plays in a few minutes, so the simulator runs a fast clock
that reaches real time when the truck arrives. During a run, **Last update** therefore reads
"N hours ago". The ETA card shows the real-world time still to go, as the model predicts it for a real
truck. The simulator card's *Arrives about* shows when the demo truck will finish.

**From the command line** (same engine):

```bash
docker compose exec backend python -m scripts.simulate_trip live NPL-CN-2026 --minutes 5
docker compose exec backend python -m scripts.simulate_trip live NPL-CN-3051 --minutes 5 --landslide-hours 3
docker compose exec backend python -m scripts.simulate_trip history --seed 4
```

## 13. Driver app (phone)

**Open it:** sign in on a phone with a driver account (or go to `/driver`). The app turns the
driver's phone into the truck's GPS tracker. It opens in the driver's preferred language; the
screenshot shows Nepali.

![Driver app on a phone](images/manual/07-driver-app.png)

1. **My trips** lists the legs assigned to the driver's phone number. Tap the trip being driven.
2. Tap **Start tracking** and allow location access when the phone asks.
3. Keep the screen open while driving. The app sends a position every few seconds and shows **Fixes
   sent**, **Waiting to upload**, **GPS accuracy**, **Last fix**, the **Current zone**, the shipment
   status and recent alerts.
4. Tap **Stop tracking** at the end of the shift.

**No signal?** In gorges such as the Trishuli valley the phone often loses coverage. The app stores
positions and uploads them together when the signal returns. The server replays them in time order,
so the track and milestones stay correct.

**Using a real phone with your laptop.** Phones share GPS only with secure (HTTPS) pages:

```bash
docker compose stop frontend
cd frontend && npm install && npm run dev:https
```

Open `https://<laptop-IP>:3000/driver` on a phone on the same Wi-Fi and accept the certificate
warning. The **Bhaktapur Test Zone** (27.6710, 85.4298) acts as a customs yard, so driving or
walking through it triggers real milestones.

## 14. Languages

The whole app is available in **English, Nepali (नेपाली) and Chinese (中文)**. Switch with the
**EN / NE / ZH** buttons: on the sign-in page, at the bottom of the menu, or at the top of the
driver app. Each user's preferred language is set on their account.

![Dashboard in Nepali](images/manual/14-nepali.png)

## 15. Alerts reference

| Alert | Kind | Triggered when |
|---|---|---|
| Entered dry port / customs | Milestone | The truck enters a customs yard or dry port zone |
| Cleared customs | Milestone | The truck leaves the customs yard |
| Entered zone / Left zone | Milestone | The truck enters or leaves another zone, such as a rest area |
| Arrived at destination | Milestone | The truck enters the destination zone |
| Unscheduled long stop | Anomaly | Standing still for more than 2 hours outside every zone. The Isolation Forest model can flag an unusual stop after 1 hour, for example at night |
| Route deviation | Anomaly | More than 500 m from the planned corridor for 3 positions in a row |
| Container door opened | Anomaly | The container's light sensor reports the door opening outside the origin, customs and destination zones |
| Temperature out of range | Cold chain | The reefer temperature leaves the allowed band |
| Humidity too high | Cold chain | Humidity rises above the allowed maximum |

Each anomaly is raised once per incident. A temperature alert, for example, closes only after the
reading is back inside the band by a safety margin, so noise near the limit does not repeat it.

## 16. How tracking works behind the scenes

Every position, from a real tracker or the simulator, passes the same steps within a fraction of a
second:

```
GPS position (IoT tracker · driver phone · demo simulator)
  → 1. Extended Kalman filter      smooths noise, rejects jumps off gorge walls
  → 2. HMM map matching (OSRM)     snaps the position onto the highway (skipped if OSRM is off)
  → 3. Geofencing (PostGIS)        zone entry/exit → milestones and status
  → 4. Anomaly detection           long stops, detours, door opening (rules + Isolation Forest)
  → 5. Cold-chain check            temperature / humidity outside the band
  → 6. ETA (XGBoost)               distance left, speed, gradient, monsoon, customs pending
  → live update on every screen (WebSocket)
```

The raw and the cleaned position are both stored, which is what **Show raw GPS** compares. Distances
use the Haversine and Vincenty formulas and PostGIS `ST_DistanceSphere`.

## 17. Giving a demo: a 10-minute script

1. **Before the audience arrives:** start the stack (`docker compose up -d`), reset the demo data
   (`docker compose exec backend python -m scripts.seed_data`) and generate three past trips on the
   Demo simulator page.
2. **Customer's view:** in one browser window, sign in as the SME owner (`+9779800000001`). Show the
   Dashboard, the search, and the NE / ZH language switch.
3. **Start the truck:** in a private window, sign in as the admin and start a 5-minute simulated trip
   on `NPL-CN-2026`.
4. **Follow it live:** in the owner's window, open `NPL-CN-2026`. The truck waits in Rasuwagadhi
   customs, then sets off. Point out each alert as it lands in the Timeline and the live feed.
5. **Show the filter:** tick **Show raw GPS** and compare the jumpy orange dots with the clean blue
   line.
6. **Show the analysis:** while it drives, open **Analytics** for stop hotspots and customs dwell.
7. **Arrival:** return for *Arrived at destination*. The status becomes *Delivered* and the leg ends.
8. **Cold chain:** start a trip on `NPL-CN-3051` and show the temperature crossing 8 °C.
9. **Driver's view (optional):** sign in on a phone as driver `+9779800000003` to show the driver app.

Afterwards, `seed_data` puts the demo shipments back to their starting state.

## 18. Troubleshooting

| Problem | What to do |
|---|---|
| The web app does not open on port 3000 | Another program uses port 3000. Stop it, or run `FRONTEND_HOST_PORT=3300 docker compose up -d frontend` and open http://localhost:3300 |
| The **Live** dot stays amber (Reconnecting…) | The backend is down or restarting: check `docker compose ps`, then `docker compose up -d` |
| The map shows no truck | No position has arrived, or the leg is not started. Press **Start leg**, start the driver app, or start a simulated trip |
| Positions arrive but the shipment does not move | The active leg uses a different device, or the device is deactivated: check the leg and **Devices** |
| Analytics is empty | There is no trip history yet: generate past trips on the Demo simulator page |
| A simulated trip vanished from the Demo simulator list | The backend restarted (for example after a code change), which stops running simulations: start it again |
| "Last update: N hours ago" during a simulated trip | Expected: the simulator's fast clock catches up at arrival |
| Driver app says GPS needs a secure page | Open it over HTTPS (`npm run dev:https`) or on `localhost` |
| Location permission denied on the phone | Allow location for the site in the browser settings and reload |
| Demo shipments are cluttered after many runs | `docker compose exec backend python -m scripts.seed_data` resets them, including alerts and track |
| Signed out unexpectedly | Logins last 60 minutes: sign in again |

Developers: the API reference (Swagger) is at http://localhost:8000/api/v1/docs.
