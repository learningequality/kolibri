# QA in the dev containers

How to run Kolibri through [`agent-containers`](https://github.com/learningequality/agent-containers#readme), sign in, and reach the states that are hard to set up.

## Start

| | Agent, or several worktrees at once | Engineer, one checkout |
|---|---|---|
| Kolibri on SQLite, with a learn-only device beside it | `agent-containers serve web` | `docker compose up web` |
| Kolibri on Postgres, Redis and Google Cloud Storage | `agent-containers serve server` | `docker compose up server` |

- `agent-containers serve` prints one `<port> <URL>` line per port: open the `8000` one. The server's output is in the log file it names last.
- `docker compose` serves on `http://localhost:8000`, and the learn-only device on `http://localhost:8081`. `web` and `server` cannot run at the same time.
- The first start provisions "QA Facility", imports the Kolibri QA Channel and generates two classes of learners, with lessons, quizzes and activity. It takes minutes.
- Run management commands in the same container: `agent-containers run web -- kolibri manage …`, or `docker compose exec web kolibri-dev-entrypoint kolibri manage …`. Without the entrypoint, `docker compose exec` runs as root and can leave files the server cannot write to.

Use `server` when a change touches Postgres-only SQL, locking, the cache, or stored files such as CSV exports and imports. Use `web` for the rest.

## Sign in

- Super admin: `admin` / `admin`.
- Learners: the username alone, because the facility does not ask learners for a password. If you turn passwords on, theirs is `password`. Usernames are in Facility > Users.
- Coach: one generated user is a facility coach, shown in Facility > Users; the password is `password`.

## Routes

- `/en/auth/#/signin`: sign-in
- `/en/learn/#/home`, `#/library`: a learner's home page and library; a course is at `#/home/course/<course session id>`
- `/en/coach/#/classes`: classes; `#/<class id>/lessons`, `/quizzes` and `/courses` list each kind
- `/en/facility/#/users`, `#/classes`, `#/data`, `#/settings`: facility management and CSV files
- `/en/device/#/content`, `#/content/manage_tasks`, `#/settings`: channels, tasks and device settings
- `/en/setup/`: the setup wizard, on an unprovisioned device only

## Check

- The area you are testing behaves as its scenarios in [`integration_testing/020-features`](https://github.com/learningequality/kolibri/tree/develop/integration_testing/020-features) describe. They are grouped by role, then by area.
- The page loads its bundles, and the console shows no errors, Content Security Policy errors included.
- An HTML5 resource from the QA channel's HTML5 folder renders. It comes from a second port.
- After a `.vue` edit, the open page reloads with the change.
- Do not test syncing to Kolibri Data Portal: its address is set to one that refuses connections, so the sync always fails.

## Set up the learn-only device

`web` starts `lod`, an unprovisioned device on this worktree's code. Open the `lod:8081` URL and follow "Group learning - Learn-only - Import individual users" in [`device-setup.feature`](https://github.com/learningequality/kolibri/blob/develop/integration_testing/020-features/superadmin/initial-setup/device-setup.feature), with these values:

- Network address: click Add new device and enter `http://web:8000` and a name, which is required. The browser's own URL for `web` does not work here: `lod` connects from inside the container network.
- Account: a generated learner, or click Use an admin account and sign in as `admin` to pick several.

The device then syncs with `web` by itself.

The QA channel is unlisted, so other devices cannot see it on `web`, and the learner's lessons show missing resources, until you allow that:

```bash
agent-containers run web -- kolibri manage devicesettings set --allow-peer-unlisted-channel-import
```

### Without the wizard

For a second learn-only device, run these in `web`. They keep its data in `/tmp/learner`. `/api/public/v1/facility/` gives the facility's ID; a user's is in the URL of their page in Facility > Users.

```bash
env KOLIBRI_HOME=/tmp/learner kolibri manage sync --baseurl http://127.0.0.1:8000 --facility <facility id> --user <user id> --username admin --password admin --no-push --no-provision --noninteractive
env KOLIBRI_HOME=/tmp/learner kolibri manage shell -c "from kolibri.core.auth.models import FacilityUser; from kolibri.core.device.utils import provision_single_user_device; provision_single_user_device(FacilityUser.objects.get(id='<user id>'))"
```

Later runs of `sync` in the same `KOLIBRI_HOME`, with `--baseurl`, `--facility`, `--user` and `--noninteractive` only, push and pull.

## Reach a state

### Facility settings

The facility uses the `formal` preset. Learners do not see download buttons and picture passwords are off, so turn these on in Facility > Settings before you test them.

### Courses

- Learners cannot open a new course's lessons until its pre-test is over. As a coach, open the course from the class's Courses page, then click Start pre-test and End pre-test.
- A learner's course URL redirects to the welcome page, the active test or the place they left off. Move between resources with the next button, `[data-testid=next-button]`, not by editing the URL.

### Video progress

Progress counts the time played, so seeking to the end adds none. Play from the start at a higher speed: `document.querySelector('video').playbackRate = 16`.

### User CSV import

The header needs every column; the import rejects a file that lacks one:

```text
UUID,USERNAME,PASSWORD,FULL_NAME,USER_TYPE,IDENTIFIER,BIRTH_YEAR,GENDER,ENROLLED_IN,ASSIGNED_TO
```

### App mode

Open the URL that the server's log prints ([Testing Kolibri in app mode](../manual_testing/app_plugin/index.rst)), with the host and port you use for `web`.

Every app-mode session signs in as the user linked to the OS user `os_user`. That link exists once the URL has been opened. To switch to another user, link that one, sign out, then open the URL again:

```bash
agent-containers run web -- kolibri manage shell -c "from kolibri.core.device.models import OSUser; OSUser.objects.filter(os_username='os_user').update(user_id='<user id>')"
```

### Channel upgrade

`/en/device/#/content/manage_channel/95a52b386f2c485cb97dd60901674a98/upgrade` offers an upgrade when the installed version is lower than Studio's. Lower it, and add the 1 back afterwards unless you ran the upgrade:

```bash
agent-containers run web -- kolibri manage shell -c "from django.db.models import F; from kolibri.core.content.models import ChannelMetadata; ChannelMetadata.objects.filter(id='95a52b386f2c485cb97dd60901674a98').update(version=F('version') - 1)"
```

### Cancelling or restarting an import

The import must still be running when you click in Device > Channels > Tasks. Pick a large channel: `/api/content/remotechannel/` gives each one's `total_file_size`. Kolibri caches that response for 5 minutes.

### Android emulator

The emulator reaches the host's server at `10.0.2.2`, with the port you use for `web`. To import the QA channel from `web`, first allow unlisted channels as above.

### Before and after

With `web` running, compare a frontend change with its base from the host:

1. `git checkout --no-overlay <base> -- <the plugin's frontend directory>`, and test once the watcher has rebuilt.
2. `git checkout --no-overlay HEAD -- <the same directory>`, and confirm that `git status --porcelain` prints nothing.

Commit your changes first: step 1 overwrites the files.
