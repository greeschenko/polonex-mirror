# polonex-mirror

Форк `mirror-clients` (upstream: `prozorro-sale/mirror-clients`, GitLab).
Клієнт синхронізує дані процедур ProZorro через Mirror API у MongoDB.

Образ збирається в GHCR і використовується в `polonex-deploy`:

    ghcr.io/greeschenko/polonex-mirror:<VERSION>

Версія — **окрема** від решти стеку: literal із файлу `VERSION`, який
оновлюється вручну. `make release` у корені POLONEX його не чіпає
(на відміну від backend/nginx/php, які живуть на спільному `RELEASE`).

## Відмінності від upstream

Один образ — багато інстансів: кожен namespace синхронізується окремим
процесом (`-ns`). У `polonex-deploy/docker-compose.dev.yml` піднято 15
сервісів (по одному на namespace) з того самого образу.

Локальні фікси поверх upstream (потрібні, щоб працювало з поточним Mirror):

- `sync_session.py` — `max_msg_size = 16 МБ` для WebSocket-повідомлень
  (інакше з'єднання рветься на великих документах);
- `base.py`, `clients/mongodb_client.py` — `**kwargs`/`**_` в
  `upsert/delete/update/noop/error` (нові поля в протоколі передаються
  далі, а не падають на зайвому аргументі);
- `Dockerfile` — фінальний `ENTRYPOINT ["python", "-m",
  "mirror_clients.sync_session"]`.

## CI

`.github/workflows/docker.yml` — за шаблоном `polonex-legacy-php`:
buildx → GHCR, гейт версійного тега за `VERSION`, кеш GHA.

---

# mirror-clients
## Overview
Client for synchronization data through Prozorro-sale Mirror

#### Implemented full protocol clients:

- MongoClient (mongodb)
- ElasticSearchClient (elasticsearch)

Test client:
- MemoryClient (memory)

## Getting Started
mirror-clients supports Python 3.6+

### For implemented clients
#### Initialize AUTH_TOKEN:
Set up auth token as environment variable
```bash
export AUTH_TOKEN=auth_token
```

#### Build
```
docker build -t mirror-clients .
```
#### Run
To run mirror-client use command:
```
docker run mirror-clients -m mirror_url -u client_url -n client_name -ns client_namespace
```
- -m - mirror url
- -u - client url
- -n - client name, set as client class attribute (`mongodb`, `elasticsearch`, etc.)
- -ns - client namespace (for mongodb `db.collection`, for elasticsearch `index`)
- --debug - debug mode for enforce debug logs

#### Examples:
#### To run mirror-clients for mongodb:
```
docker run mirror-clients -m http://0.0.0.0:8080/ws -u mongodb://localhost:27017 -n mongodb -ns procedures.procedures
```

#### To run mirror-clients for elasticsearch:

- -u - client url
- -i - index

```
docker run mirror-clients -m http://0.0.0.0:8187/ws -u localhost -n elasticsearch -ns procedures
```

### For custom clients
#### mirror-clients maintain 2 client protocol

SimpleMirrorClient protocol have to implement next operations:

- upsert
- noop
- get_initial_point
- get_timestamp

FullMirrorClient protocol have to implement next operation:

- upsert
- noop
- get_initial_point
- get_timestamp
- update
- delete
- get_ids_since_timestamp

To create custom client you should create your file inside `mirror_clients/clients` dir,
create custom class and inherit it from one of the described above,
implement abstract method and set `client_name` as class attribute.
Go to the `mirror_clients/sync_session.py` file and import your custom class.

Then build and run as described in the `For implemented clients` section.



# If you are not familiar with `docker`

### Installation
```
pip install mirror-clients
```
### Running
```
python3 mirror_clients/sync_session.py -m mirror_url -u client_url -n client_name -ns client_namespace
```
