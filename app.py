"""Point d’entrée Windows et API locale du tableau de bord."""

from datetime import date, datetime
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from threading import Timer
import webbrowser

from flask import Flask, Response, abort, jsonify, render_template, request, send_file
from werkzeug.serving import make_server

from momentum.dashboard import Dashboard
from momentum.indicators import MA_WINDOWS
from momentum.strategy import RULES, STRATEGY


def create_app(root=None, clock=None):
    root = Path(root) if root is not None else Path(__file__).resolve().parent
    app = Flask(__name__)
    app.json.sort_keys = False
    app.config.update(TRUSTED_HOSTS=["127.0.0.1", "localhost", "::1"],
                      MAX_CONTENT_LENGTH=10 * 1024 * 1024)
    dashboard = Dashboard(root)
    app.extensions["momentum"] = dashboard
    now = clock or (lambda: datetime.now().astimezone())
    token = token_urlsafe(32)

    # La page et ses scripts restent cohérents pendant toute la durée du serveur,
    # même si une mise à jour remplace les fichiers du projet avant son redémarrage.
    index_template = app.jinja_env.get_template("index.html")
    scripts = {name: (Path(app.static_folder) / name).read_bytes()
               for name in ("charts.js", "dashboard.js")}

    def static_file(filename):
        if filename in scripts:
            return Response(scripts[filename], mimetype="text/javascript")
        return app.send_static_file(filename)

    app.view_functions["static"] = static_file

    @app.before_request
    def guard_mutations():
        if request.method == "POST" and not compare_digest(request.headers.get("X-Local-Token", ""), token):
            abort(403)

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        if (request.path.startswith("/api") or request.endpoint == "index" or
                request.endpoint == "static" and request.view_args["filename"] in scripts):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(ValueError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.get("/")
    def index():
        series = {key: spec for key, spec in dashboard.specs.items() if spec["provider"] != "basket"}
        return render_template(index_template, token=token, series=series, rules=RULES,
                               strategy=STRATEGY, ma_windows=MA_WINDOWS)

    @app.post("/api/calculate")
    def calculate():
        payload = request.get_json()
        mode = payload.get("mode", "current")
        requested = date.fromisoformat(payload["date"]) if payload.get("date") else None
        return jsonify(dashboard.calculate(mode, requested, now(), payload.get("include_bitcoin") is not False))

    @app.post("/api/chart-preference")
    def chart_preference():
        payload = request.get_json()
        dashboard.set_chart_preference(payload["envelope"], payload["asset"], payload["periods"])
        return jsonify(ok=True)

    @app.post("/api/refresh")
    def refresh():
        payload = request.get_json(silent=True) or {}
        return jsonify(dashboard.refresh(recent=payload.get("recent") is True))

    @app.post("/api/approval")
    def approval():
        payload = request.get_json()
        target, proxy = payload.get("target"), payload.get("proxy")
        valid = {(asset["signal"], asset["proxy"]) for env in dashboard.config["envelopes"].values()
                 for asset in env["assets"] if "proxy" in asset}
        if (target, proxy) not in valid or not isinstance(payload.get("approved"), bool):
            raise ValueError("Association de proxy inconnue.")
        dashboard.set_approval(target, proxy, payload["approved"])
        return jsonify(ok=True)

    @app.post("/api/import")
    def import_csv():
        key = request.form.get("series")
        spec = dashboard.specs.get(key)
        file = request.files.get("file")
        if file is None or spec is None or spec["provider"] == "basket":
            raise ValueError("Sélectionnez une série et un fichier CSV.")
        if request.form.get("confirm") != "on":
            raise ValueError("Confirmez l’identité, la devise et le type de cours.")
        dashboard.save_series(key, file.read(), "CSV manuel · " + file.filename[:100], now().isoformat(), manual=True)
        return jsonify(ok=True)

    @app.get("/api/archive/<day>")
    def archive(day):
        key = date.fromisoformat(day).isoformat()
        strategy = request.args.get("strategy", STRATEGY).lower()
        if strategy not in {"i3", "i", "g"}:
            abort(400)
        suffixes = [f"-{strategy}-btc", f"-{strategy}"]
        if "strategy" not in request.args:
            suffixes.extend(["-i-btc", "-i", "-g", ""])
        file = next((path for suffix in suffixes
                     if (path := dashboard.paths["signals"] / f"{key}{suffix}.json").exists()), None)
        if file is None:
            abort(404)
        return send_file(file, as_attachment=True, download_name=f"momentum-{file.name}", mimetype="application/json")

    return app


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    options = parser.parse_args()
    server = make_server("127.0.0.1", options.port, create_app(), threaded=True)
    address = f"http://127.0.0.1:{server.server_port}"
    print(f"Momentum Dashboard — {address}", flush=True)
    if not options.no_browser:
        Timer(.3, webbrowser.open, args=(address,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

