# PUBG tournament finder: data

Community PUBG Mobile tournaments and scrims that pay prizes. `update.py` refreshes `data.json` every 3 hours.

- `data.json`: tournaments, organisers and currency rates
- `bgmi.json`: the same for BGMI in India, always kept apart
- `news.json`: short posts shown inside the app
- `phones.json`: phones allowed to use the app, one line each: `{"name": "Friend", "code": "ABCD-EFGH"}`
- `app.json`: the newest version of the app, which the app downloads and installs by itself
