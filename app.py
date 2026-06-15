"""METAR Reader — a Flask web app that turns cryptic aviation weather
reports into plain English."""

from flask import Flask, render_template, request

from metar import MetarError, report_for

app = Flask(__name__)


@app.route("/", methods=["GET", "POST"])
def index():
    code = (request.values.get("code") or "").strip().upper()
    report = None
    error = None

    if code:
        try:
            report = report_for(code)
        except MetarError as exc:
            error = str(exc)

    return render_template("index.html", code=code, report=report, error=error)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
