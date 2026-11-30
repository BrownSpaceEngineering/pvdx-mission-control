# Monorepo for Brown Space Engineering's PVDX Mission Control Repo and Ground Station Services

## Project Structure

- `/webapp` - Frontend and backend for the PVDX Mission Control Web App
- `/ground_station` - The message contract between the web app and the ground station,
                    and a mock ground station for development. The CFDP, USLP and radio
                    code live in gr-ccsds and run on the ground station computer.
- `/services` - Service configs for running web app deployment, frontend, backend, database

## Running/Building the Project (IN PROGRESS)

To run everything locally, install Redis (`brew install redis`) and use four terminals:

```sh
redis-server

cd webapp/backend && uv sync
uv run python manage.py create-user <username>   # once; team accounts
uv run python main.py                            # API on http://127.0.0.1:8000

cd ground_station && uv sync && uv run python main.py   # mock ground station

cd webapp/frontend && npm install && npm run dev        # http://localhost:3000
```

Students draw and submit images at `/learn`. The team reviews images, sends
commands and starts passes at `/team`. Use `localhost` in the browser, not
`127.0.0.1`, or the team login won't stick.

### `/webapp`

- `/webapp/frontend`
Run `npm install` to install dependencies, `npm run dev`
to launch next.js development server.

- `/webapp/backend`
Run `uv sync` to synchronize dependencies
then activate the virtual environment with
`source .venv/bin/activate`. See `webapp/backend/README.md`.

### `/ground_station`

Run `uv sync` to synchronize dependencies
then activate the virtual environment with
`source .venv/bin/activate`. See `ground_station/README.md` for the message contract.
