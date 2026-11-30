# 🚀 Getting started with Strapi

Strapi comes with a full featured [Command Line Interface](https://docs.strapi.io/dev-docs/cli) (CLI) which lets you scaffold and manage your project in seconds.

## Importing CSV data

Stop Strapi and back up the database before importing. Run the importer from
the project directory after Strapi has created its tables:

```sh
python3 scripts/import_csv.py
```

Install the importer dependencies to read the project `.env` file and use
PostgreSQL:

```sh
python3 -m pip install -r scripts/requirements-import.txt
```

The importer reads database settings from the project's `.env`, regardless of
the current directory. Exported environment variables take precedence over
`.env`, and command-line options take precedence over both. If `.env` is absent,
SQLite works without installing these dependencies. With no database client
specified, SQLite uses `.tmp/data.db`; `--db` overrides the file, and
`DATABASE_FILENAME` supplies the default. Set `DATABASE_CLIENT=postgres` in
`.env` or the environment (or pass `--client postgres`) to use PostgreSQL.

For PostgreSQL it uses `DATABASE_URL`, or `DATABASE_HOST`, `DATABASE_PORT`,
`DATABASE_NAME`, `DATABASE_USERNAME` and `DATABASE_PASSWORD` with the same
defaults as Strapi. `DATABASE_SCHEMA` defaults to `public`. If set,
`DATABASE_SSL=true` enables certificate and hostname verification;
`DATABASE_SSL_REJECT_UNAUTHORIZED=false` permits unverified TLS. Set
`DATABASE_SSL=false` to disable TLS. For a custom CA or client certificates,
use libpq's `PGSSLROOTCERT`, `PGSSLCERT` and `PGSSLKEY` file-path environment
variables; Strapi's `DATABASE_SSL_CA`, `DATABASE_SSL_CERT` and
`DATABASE_SSL_KEY` values are not used by the importer. When `DATABASE_SSL` is
unset, libpq's connection string and `PGSSLMODE` settings control TLS.

The import refuses to overwrite existing rows unless `--replace` is supplied.
Replacing deletes existing rows in the imported tables; all changes are made
in one transaction and rolled back if an error occurs.

### `develop`

Start your Strapi application with autoReload enabled. [Learn more](https://docs.strapi.io/dev-docs/cli#strapi-develop)

```
npm run develop
# or
yarn develop
```

### `start`

Start your Strapi application with autoReload disabled. [Learn more](https://docs.strapi.io/dev-docs/cli#strapi-start)

```
npm run start
# or
yarn start
```

### `build`

Build your admin panel. [Learn more](https://docs.strapi.io/dev-docs/cli#strapi-build)

```
npm run build
# or
yarn build
```

## ⚙️ Deployment

Strapi gives you many possible deployment options for your project including [Strapi Cloud](https://cloud.strapi.io). Browse the [deployment section of the documentation](https://docs.strapi.io/dev-docs/deployment) to find the best solution for your use case.

```
yarn strapi deploy
```

## 📚 Learn more

- [Resource center](https://strapi.io/resource-center) - Strapi resource center.
- [Strapi documentation](https://docs.strapi.io) - Official Strapi documentation.
- [Strapi tutorials](https://strapi.io/tutorials) - List of tutorials made by the core team and the community.
- [Strapi blog](https://strapi.io/blog) - Official Strapi blog containing articles made by the Strapi team and the community.
- [Changelog](https://strapi.io/changelog) - Find out about the Strapi product updates, new features and general improvements.

Feel free to check out the [Strapi GitHub repository](https://github.com/strapi/strapi). Your feedback and contributions are welcome!

## ✨ Community

- [Discord](https://discord.strapi.io) - Come chat with the Strapi community including the core team.
- [Forum](https://forum.strapi.io/) - Place to discuss, ask questions and find answers, show your Strapi project and get feedback or just talk with other Community members.
- [Awesome Strapi](https://github.com/strapi/awesome-strapi) - A curated list of awesome things related to Strapi.

---

<sub>🤫 Psst! [Strapi is hiring](https://strapi.io/careers).</sub>
