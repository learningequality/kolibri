# Kolibri WX PyInstaller App
Cross-platform Kolibri app

### Requirements

- **uv**: Required for managing Python and dependencies.
  Install from [docs.astral.sh/uv](https://docs.astral.sh/uv/getting-started/installation/).

- **`wget`:** Required for downloading the Kolibri wheel.
  - **Linux/macOS:** Usually preinstalled. You can verify by running `wget --version`.
  - **Windows:**
    If `wget` is not available in Git Bash, install it using one of the following methods:

    1. **Manual Installation**
       - Download the EXE from [eternallybored.org](https://eternallybored.org/misc/wget/).
       - Move `wget.exe` to a directory in your `PATH` (e.g., `C:\WINDOWS\system32`).
       - Open Git Bash and run `wget --version` to verify.

    2. **Using Chocolatey**
       - Open Command Prompt or PowerShell as Administrator.
       - Run: `choco install wget`
       - In Git Bash, verify with: `wget --version`

- **Microsoft Edge WebView2 Runtime:** Required on **Windows** for the application interface.
    - This is pre-installed on most modern Windows systems.
      - It can also be downloaded from the [official Microsoft website](https://developer.microsoft.com/en-us/Microsoft-edge/webview2/?form=MA13LH) (the "Evergreen Bootstrapper" is the easiest option).

### Supported Platforms

- Linux
- macOS
- Windows (Git Bash)


**Windows Note:** Build must be run in Git Bash on Windows.

**Note:** Builds must be run natively on the platform you're targeting.


## Development Environment Setup

- **Clone the Repository:**
  ```
  git clone https://github.com/learningequality/kolibri-app.git
  cd kolibri-app
  ```

- **Install Build Dependencies:**
This step installs PyInstaller and other Python packages required by the build process:
  ```
  make dependencies
  ```

- **Install the Application Package (Optional):**
If you plan to make changes to the kolibri-app wrapper code and want it recognized as an installed package in your environment:
  ```
  uv sync
  ```


## Build the Application
The general workflow is to stage a Kolibri Python wheel (`.whl`) and then use PyInstaller to package it.

- **Build and Prepare the Workspace Kolibri Wheel:**
Bundles the Kolibri you have checked out:
  ```
  make stage-workspace-whl
  ```

- **Or Fetch and Prepare a Kolibri Wheel from a URL:**
Requires a wheel with `kolibri/_version.py` — no [published release](https://github.com/learningequality/kolibri/releases) has one yet.
  ```
  make get-whl whl="<URL_TO_KOLIBRI_WHL_FILE>"
  ```
  This command will:
  *   Download the wheel into the `whl/` directory.
  *   Extract and install the wheel's contents into `kolibrisrc/`.
  *   Run post-installation tasks, including generating localized loading pages into `src/kolibri_app/assets/`.

- **Build the Unpackaged Desktop Application:**
This uses PyInstaller to create an executable application bundle.
  ```
  make pyinstaller
  ```
The output will be located in the `dist/` directory.


## Running from Source (for Development)
After fetching and preparing the Kolibri wheel (Step 1 in "Building the Application"), you can run the application directly from your local source code for development and testing of the `kolibri-app` wrapper:
```
make run-dev
```
This uses the Kolibri library from `kolibrisrc/` and the `kolibri-app` code and assets from your `src/` directory.


## Running the `kolibri` command
Both apps include a `kolibri` command that acts on the same data as the app.

- **Windows:** the installer adds it to the `PATH`. Open a new Command Prompt or PowerShell window and run:
  ```
  kolibri manage help
  ```
- **macOS:** run it by its full path in Terminal:
  ```
  /Applications/Kolibri.app/Contents/MacOS/kolibri manage help
  ```

`start`, `stop`, `restart` and `services` are not available. Use the Kolibri app to start and stop Kolibri.


## Exporting a p12 certificate for codesigning
To export the necessary p12 certificate used for codesigning, first be sure to have the certificate from developer.apple.com in your keychain. The certificate should be something like Developer ID Application: Foundation for Learning Equality ([ID of numbers and letters]). If you need to request the certificate to add to your keychain, follow [the instructions provided by Apple here](https://support.apple.com/guide/keychain-access/request-a-certificate-authority-kyca2793/mac).

Then, be sure that the certificate is valid (selecting it will show a checkmark and say that it is valid), and that it has an associated private key. You can check if there is a private key in keychain access. Next to the name on the left, there should be a toggle, which would open to show that there is a private key, associated with your name. This is the bundle that is able to be exported. Using a certificate without this associated private key will NOT work.

Once you have confirmed that the private key is linked with the certificate, right click, Export, and then select p12 as the file option. If there is no p12 as an option, your certificate does not have the private key.

Choose a password that will be associate with the certificate, and enter when prompted (also, write it down because you will not access it again). Add the password and the file in 1Password for team access.


## Creating a signed build

`make codesign-mac`

You will need to set the proper credentials for signing via environment variables.
The script will explain what environment variables you need to set if they aren't set.

On Mac, after this process, you need to wait for an email from Apple explaining that
the build was successfully verified. Then, run the following command, which adds Apple's
verification to the app so that it can be recognized when run offline:

`xcrun stapler staple dist/Kolibri.app`

Make sure these steps are performed before packaging the build.

## Creating an app installer package

`make build-dmg`
