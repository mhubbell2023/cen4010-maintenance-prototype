# cen4010-maintenance-prototype

A simple Flask maintenance request portal prototype.

## Prerequisites

- Python 3.10 or later
- Windows PowerShell

## Installation

From the project directory, create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the required Python packages:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Run the application

Start the Flask development server:

```powershell
python app.py
```

If `app.py` does not start the server, use Flask's CLI instead:

```powershell
flask --app app run
```

Open http://127.0.0.1:5000 in a browser. To stop the server, press `Ctrl+C`.