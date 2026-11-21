/*
 * @jest-environment-options {"url": "http://kolibri.local:8080/device/#/settings"}
 */
import { render, screen, waitFor, within } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import client from 'kolibri/client';
import urls from 'kolibri/urls';
import clientFactory from 'kolibri/utils/baseClient';
import redirectBrowser from 'kolibri/utils/redirectBrowser';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { httpPortStrings } from 'kolibri-common/strings/httpPortStrings';
import HttpPortControl from '../index.vue';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri/utils/redirectBrowser');
jest.mock('kolibri/utils/baseClient', () => {
  const probe = jest.fn();
  probe.interceptors = { response: { use: jest.fn() } };
  return { __esModule: true, default: () => probe };
});

const {
  browserPortMismatch$,
  changePortAction$,
  portChangeUnconfirmed$,
  portFetchError$,
  portInUseByProcess$,
  portLabel$,
  portOutOfRange$,
  portPermissionDenied$,
  restartingOnPort$,
  setByEnvironmentVariable$,
  stillOnPort$,
} = httpPortStrings;

const probe = clientFactory();

function serve({ port = 8080, readonlyReason = null, post = acceptPort } = {}) {
  client.mockImplementation(({ method }) => {
    if (method === 'POST') {
      return post();
    }
    return Promise.resolve({ data: { port, readonly_reason: readonlyReason } });
  });
}

function rejectWith(id, message = '') {
  return () =>
    Promise.reject({
      response: { status: 400, data: [{ id, metadata: { field: 'port', message } }] },
    });
}

function acceptPort() {
  return Promise.resolve({ data: {} });
}

function portField() {
  return screen.findByRole('spinbutton', { name: portLabel$() });
}

function postedPorts() {
  return client.mock.calls.filter(([{ method }]) => method === 'POST').map(([{ data }]) => data);
}

async function enterPort(user, port) {
  const field = await portField();
  await user.clear(field);
  await user.type(field, String(port));
}

describe('HttpPortControl', () => {
  let user;

  beforeEach(() => {
    jest.useFakeTimers();
    user = userEvent.setup({ advanceTimers: jest.advanceTimersByTime });
    urls.__echoUrls();
    client.mockReset();
    probe.mockReset();
    redirectBrowser.mockReset();
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it('shows the port Kolibri is served on', async () => {
    serve();
    render(HttpPortControl);
    expect(await portField()).toHaveValue(8080);
  });

  it('says what holds the port when the claim fails, and keeps the current port', async () => {
    serve({ post: rejectWith('PORT_IN_USE_BY_PROCESS', 'nginx (nginx.service)') });
    render(HttpPortControl);
    await enterPort(user, 80);
    await user.click(screen.getByRole('button', { name: changePortAction$() }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      portInUseByProcess$({ port: 80, process: 'nginx (nginx.service)' }),
    );
    expect(await portField()).toHaveValue(8080);
    expect(redirectBrowser).not.toHaveBeenCalled();
  });

  it.each([
    [
      'an unidentified program',
      rejectWith('PORT_IN_USE'),
      () => httpPortStrings.portInUse$({ port: 80 }),
    ],
    [
      'the user running a program',
      rejectWith('PORT_IN_USE_BY_USER', 'root'),
      () => httpPortStrings.portInUseByUser$({ port: 80, user: 'root' }),
    ],
    [
      'the operating system error',
      rejectWith('PORT_UNAVAILABLE', 'Address not available'),
      () => httpPortStrings.portUnavailable$({ port: 80, detail: 'Address not available' }),
    ],
    [
      'a refused permission',
      rejectWith('PORT_PERMISSION_DENIED'),
      () => portPermissionDenied$({ port: 80 }),
    ],
  ])('names %s when the claim fails', async (_, post, expected) => {
    serve({ post });
    render(HttpPortControl);
    await enterPort(user, 80);
    await user.click(screen.getByRole('button', { name: changePortAction$() }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      `${expected()} ${stillOnPort$({ port: 8080 })}`,
    );
  });

  it.each([
    ['a server error', { response: { status: 500 } }],
    ['a network error', { response: { status: 0 } }],
  ])('does not claim the old port is kept after %s', async (_, error) => {
    serve({ post: () => Promise.reject(error) });
    render(HttpPortControl);
    await enterPort(user, 8081);
    await user.click(screen.getByRole('button', { name: changePortAction$() }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      portChangeUnconfirmed$({ port: 8081 }),
    );
    expect(screen.getByRole('alert')).not.toHaveTextContent(stillOnPort$({ port: 8080 }));
  });

  it('says the port is unchanged when the request is refused', async () => {
    serve({
      post: () =>
        Promise.reject({
          response: {
            status: 403,
            data: [{ id: 'PERMISSION_DENIED', metadata: { view: 'Http Port' } }],
          },
        }),
    });
    render(HttpPortControl);
    await enterPort(user, 8081);
    await user.click(screen.getByRole('button', { name: changePortAction$() }));

    expect(await screen.findByRole('alert')).toHaveTextContent(stillOnPort$({ port: 8080 }));
    expect(screen.getByRole('alert')).not.toHaveTextContent(portChangeUnconfirmed$({ port: 8081 }));
  });

  it('offers no field when the browser reaches Kolibri through another port', async () => {
    serve({ port: 9000 });
    render(HttpPortControl);

    await waitFor(() =>
      expect(screen.getByTestId('http-port-readonly')).toHaveTextContent(
        browserPortMismatch$({ port: 9000 }),
      ),
    );
    expect(screen.queryByRole('spinbutton')).not.toBeInTheDocument();
  });

  it('explains why the port cannot be changed instead of offering the field', async () => {
    serve({ readonlyReason: 'ENVIRONMENT_VARIABLE' });
    render(HttpPortControl);

    await waitFor(() =>
      expect(screen.getByTestId('http-port-readonly')).toHaveTextContent(
        setByEnvironmentVariable$({ port: 8080 }),
      ),
    );
    expect(screen.queryByRole('spinbutton')).not.toBeInTheDocument();
  });

  describe('with disabledMessage', () => {
    const MESSAGE = 'Save other changes first.';

    it('disables the field and Change port, which the message describes', async () => {
      serve();
      render(HttpPortControl, { props: { disabledMessage: MESSAGE } });

      expect(await portField()).toBeDisabled();
      const change = screen.getByRole('button', { name: changePortAction$() });
      expect(change).toBeDisabled();
      expect(change).toHaveAccessibleDescription(MESSAGE);
      expect(screen.queryByText(MESSAGE)).toBeInTheDocument();
    });

    it('leaves out the message when the port cannot be changed anyway', async () => {
      serve({ readonlyReason: 'ENVIRONMENT_VARIABLE' });
      render(HttpPortControl, { props: { disabledMessage: MESSAGE } });

      await waitFor(() => expect(screen.getByTestId('http-port-readonly')).toBeInTheDocument());
      expect(screen.queryByText(MESSAGE)).not.toBeInTheDocument();
    });
  });

  it('shows a loader until the port is known', async () => {
    let respond;
    client.mockReturnValue(new Promise(resolve => (respond = resolve)));
    render(HttpPortControl);

    expect(screen.getByTestId('http-port-loading')).toBeInTheDocument();
    expect(screen.queryByRole('spinbutton')).not.toBeInTheDocument();

    respond({ data: { port: 8080, readonly_reason: null } });
    expect(await portField()).toHaveValue(8080);
    expect(screen.queryByTestId('http-port-loading')).not.toBeInTheDocument();
  });

  it('says so when the port cannot be loaded', async () => {
    client.mockRejectedValue({ response: { status: 500 } });
    render(HttpPortControl);

    expect(await screen.findByRole('alert')).toHaveTextContent(portFetchError$());
    expect(screen.queryByTestId('http-port-loading')).not.toBeInTheDocument();
  });

  it('offers Change only for a valid port other than the served one', async () => {
    serve();
    render(HttpPortControl);
    const change = () => screen.getByRole('button', { name: changePortAction$() });
    await portField();
    expect(change()).toBeDisabled();
    expect(screen.queryByText(portOutOfRange$())).not.toBeInTheDocument();

    for (const port of [0, 1.5, 70000]) {
      await enterPort(user, port);
      expect(change()).toBeDisabled();
      expect(screen.getByText(portOutOfRange$())).toBeInTheDocument();
    }
    await enterPort(user, 8080);
    await user.keyboard('{Enter}');
    await jest.advanceTimersByTimeAsync(0);
    expect(postedPorts()).toEqual([]);

    await enterPort(user, 1);
    expect(change()).toBeEnabled();
  });

  it('submits the port when Enter is pressed in the field', async () => {
    serve();
    probe.mockReturnValue(new Promise(() => {}));
    render(HttpPortControl);
    await enterPort(user, 8081);
    await user.keyboard('{Enter}');

    await waitFor(() => expect(postedPorts()).toEqual([{ port: 8081 }]));
  });

  it('opens the new address only once Kolibri answers on it', async () => {
    serve();
    probe.mockRejectedValue({ response: { status: 0 } });
    render(HttpPortControl);
    await enterPort(user, 8081);
    await user.click(screen.getByRole('button', { name: changePortAction$() }));

    await waitFor(() =>
      expect(probe).toHaveBeenCalledWith(
        expect.objectContaining({
          url: 'http://kolibri.local:8081/static/assets/favicons/logo.ico',
        }),
      ),
    );
    expect(screen.getByRole('status')).toHaveTextContent(restartingOnPort$({ port: 8081 }));
    await jest.advanceTimersByTimeAsync(5000);
    expect(redirectBrowser).not.toHaveBeenCalled();

    probe.mockResolvedValue({ status: 200 });
    await jest.advanceTimersByTimeAsync(5000);
    expect(redirectBrowser).toHaveBeenCalledWith('http://kolibri.local:8081/device/#/settings');
    expect(redirectBrowser).toHaveBeenCalledTimes(1);
  });

  it('drops the port from the address when it is the default', async () => {
    serve();
    probe.mockResolvedValue({ status: 200 });
    render(HttpPortControl);
    await enterPort(user, 80);
    await user.click(screen.getByRole('button', { name: changePortAction$() }));

    await waitFor(() =>
      expect(redirectBrowser).toHaveBeenCalledWith('http://kolibri.local/device/#/settings'),
    );
  });

  describe('with requireConfirmation', () => {
    it('changes the port only once confirmed', async () => {
      serve();
      probe.mockReturnValue(new Promise(() => {}));
      render(HttpPortControl, { props: { requireConfirmation: true } });
      await enterPort(user, 8081);
      await user.click(screen.getByRole('button', { name: changePortAction$() }));

      const dialog = await screen.findByRole('dialog');
      expect(postedPorts()).toEqual([]);

      await user.click(within(dialog).getByRole('button', { name: changePortAction$() }));
      await waitFor(() => expect(postedPorts()).toEqual([{ port: 8081 }]));
    });

    it('leaves the port unchanged when cancelled', async () => {
      serve();
      render(HttpPortControl, { props: { requireConfirmation: true } });
      await enterPort(user, 8081);
      await user.click(screen.getByRole('button', { name: changePortAction$() }));
      await user.click(
        within(await screen.findByRole('dialog')).getByRole('button', {
          name: coreStrings.cancelAction$(),
        }),
      );

      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(postedPorts()).toEqual([]);
    });
  });

  describe('while the port changes', () => {
    async function startChange({ requireConfirmation }) {
      render(HttpPortControl, { props: { requireConfirmation } });
      await enterPort(user, 8081);
      await user.click(screen.getByRole('button', { name: changePortAction$() }));
      if (requireConfirmation) {
        await user.click(
          within(await screen.findByRole('dialog')).getByRole('button', {
            name: changePortAction$(),
          }),
        );
      }
    }

    async function expectBlockingStatus() {
      const dialog = await screen.findByRole('dialog');
      expect(within(dialog).getByRole('status')).toBeInTheDocument();
      expect(within(dialog).queryByRole('button')).not.toBeInTheDocument();
      expect(dialog).toContainElement(document.activeElement);
      await user.keyboard('{Escape}');
      expect(screen.getByRole('dialog')).toBe(dialog);
      expect(within(dialog).getByRole('status')).toBeInTheDocument();
      return dialog;
    }

    it.each([false, true])(
      'shows the restart in a dialog that cannot be dismissed (requireConfirmation %s)',
      async requireConfirmation => {
        serve();
        probe.mockReturnValue(new Promise(() => {}));
        await startChange({ requireConfirmation });

        await waitFor(() => expect(postedPorts()).toEqual([{ port: 8081 }]));
        const dialog = await expectBlockingStatus();
        expect(within(dialog).getByRole('status')).toHaveTextContent(
          restartingOnPort$({ port: 8081 }),
        );
      },
    );

    it('removes the dialog and shows the reason when the claim fails', async () => {
      const reject = rejectWith('PORT_PERMISSION_DENIED');
      // KDS KModal refocuses itself on the next tick, after the busy dialog has gone if the
      // claim fails within the same tick.
      serve({ post: () => new Promise(resolve => setTimeout(resolve)).then(reject) });
      await startChange({ requireConfirmation: true });

      expect(await screen.findByRole('alert')).toHaveTextContent(
        portPermissionDenied$({ port: 8081 }),
      );
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
  });
});
