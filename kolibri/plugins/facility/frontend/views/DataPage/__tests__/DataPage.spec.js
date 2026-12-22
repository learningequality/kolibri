import { render, screen, waitFor, within } from '@testing-library/vue';
import '@testing-library/jest-dom';
import userEvent from '@testing-library/user-event';
import VueRouter from 'vue-router';
import { createTranslator } from 'kolibri/utils/i18n';
import client from 'kolibri/client';
import urls from 'kolibri/urls';
import useFacility from 'kolibri-common/composables/useFacility';
import { TaskStatuses, TaskTypes } from 'kolibri-common/utils/syncTaskUtils';
import makeStore from '../../../__tests__/utils/makeStore';
import { PageNames } from '../../../constants';
import ImportInterface from '../ImportInterface';
import SyncInterface from '../SyncInterface';
import DataPage, { pageTitleStrings } from '../index.vue';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');

const { documentTitle$ } = pageTitleStrings;
const {
  pageHeading$,
  download$,
  generateLogButtonText$,
  submitText$,
  startDateLegendText$,
  endDateLegendText$,
  logExportFailed$,
} = createTranslator(DataPage.name, DataPage.$trs);
const {
  sectionTitle$,
  generateCSV$,
  regenerateCSV$,
  generatingCSV$,
  downloadCSV$,
  csvReady$,
  csvExportFailed$,
} = createTranslator(ImportInterface.name, ImportInterface.$trs);
const { syncData$ } = createTranslator(SyncInterface.name, SyncInterface.$trs);
const queuedExport = {
  id: 'export',
  facility_id: 'facility-1',
  type: TaskTypes.EXPORTUSERSTOCSV,
  status: TaskStatuses.QUEUED,
};
const retryExport = { ...queuedExport, id: 'retry' };
const postTask = jest.fn();
const clearTask = jest.fn();
const listTasks = jest.fn();
const fileInfo = jest.fn();
const taskUrl = '/kolibri:core:task_list';

const logExports = {
  session: { ...queuedExport, id: 'session', type: TaskTypes.EXPORTSESSIONLOGCSV },
  summary: { ...queuedExport, id: 'summary', type: TaskTypes.EXPORTSUMMARYLOGCSV },
};

function pollWithTasks(...tasks) {
  listTasks.mockResolvedValueOnce({ data: tasks });
}

async function renderPage(store) {
  const router = new VueRouter({
    routes: [
      { path: '/data', name: PageNames.DATA_EXPORT_PAGE },
      { path: '/data/import', name: PageNames.IMPORT_CSV_PAGE },
    ],
  });
  await router.push({ name: PageNames.DATA_EXPORT_PAGE });
  return render(DataPage, { store, router });
}

function holdNextStart() {
  let rejectStart;
  postTask.mockReturnValueOnce(
    new Promise((_, reject) => {
      rejectStart = reject;
    }),
  );
  return rejectStart;
}

function logControls(logType) {
  return within(screen.getByTestId(`${logType}-log-status`).parentElement);
}

async function generateLog(user, logType) {
  await user.click(logControls(logType).getByRole('button', { name: generateLogButtonText$() }));
  for (const [label, date] of [
    [startDateLegendText$(), '2025-01-02'],
    [endDateLegendText$(), '2025-01-03'],
  ]) {
    const input = screen.getByLabelText(label, { selector: 'input' });
    await user.clear(input);
    await user.type(input, date);
    await jest.advanceTimersByTimeAsync(750);
  }
  await user.click(screen.getByRole('button', { name: submitText$() }));
}

async function renderWithFakeTimers(store) {
  jest.useFakeTimers();
  const user = userEvent.setup({ advanceTimers: jest.advanceTimersByTime });
  await renderPage(store);
  await jest.advanceTimersByTimeAsync(0);
  return user;
}

describe('DataPage', () => {
  let store;

  beforeEach(async () => {
    urls.__echoUrls();
    store = makeStore();
    store.commit('manageCSV/RESET_STATE');
    postTask.mockReset().mockResolvedValue({ data: queuedExport });
    clearTask.mockReset().mockResolvedValue({ data: [] });
    listTasks.mockReset().mockResolvedValue({ data: [] });
    fileInfo.mockReset().mockResolvedValue({ data: { user: null, session: null, summary: null } });
    client.mockReset().mockImplementation(async ({ method = 'GET', url, data }) => {
      if (method === 'POST' && url === taskUrl) {
        const response = await postTask(data);
        expect(data.type).toBe(response.data.type);
        return response;
      }
      if (method === 'GET' && url === taskUrl) {
        return listTasks();
      }
      if (
        method === 'GET' &&
        url === '/kolibri:kolibri.plugins.facility:exportedcsvinfo/facility-1'
      ) {
        return fileInfo();
      }
      if (method === 'GET' && url === '/kolibri:kolibri.plugins.facility:firstlogdate/facility-1') {
        return { data: { first_log_date: '2025-01-01' } };
      }
      if (method === 'GET' && url === '/kolibri:core:facility_detail/facility-1') {
        return { data: { id: 'facility-1', name: 'Facility', dataset: { registered: false } } };
      }
      if (method === 'POST' && /^\/kolibri:core:task_clear\/[^/]+$/.test(url)) {
        return clearTask(url);
      }
      if (
        method === 'GET' &&
        [
          '/kolibri:core:facility_list',
          '/kolibri:core:facilitydataset_list',
          '/kolibri:core:generatecsvlogrequest_list',
        ].includes(url)
      ) {
        return { data: [] };
      }
      throw new Error(`Unexpected request: ${method} ${url}`);
    });
    await useFacility().setFacilityId('facility-1');
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it('titles the tab "Manage Data" with a hidden h1, its sections as h2s', async () => {
    document.title = '';
    await renderPage(store);
    await waitFor(() => expect(document.title).toBe(`${documentTitle$()} - Kolibri`));
    const headings = screen.queryAllByRole('heading', { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent(documentTitle$());
    expect(headings[0]).toHaveClass('visuallyhidden');
    for (const name of [pageHeading$(), sectionTitle$(), syncData$()]) {
      expect(screen.getByRole('heading', { level: 2, name })).toBeInTheDocument();
    }
  });

  it('announces a failed user export without moving focus or enabling Download', async () => {
    const user = await renderWithFakeTimers(store);
    const notice = screen.getByTestId('user-export-status');
    expect(notice).toHaveAttribute('aria-live', 'polite');
    expect(notice).toHaveAttribute('dir', 'auto');
    expect(notice).toBeEmptyDOMElement();
    const download = screen.getByRole('button', { name: downloadCSV$() });
    expect(download).toBeDisabled();
    const generate = screen.getByRole('button', { name: generateCSV$() });
    const exportControls = within(generate.parentElement);
    await user.click(generate);
    expect(await exportControls.findByRole('progressbar')).toBeInTheDocument();
    expect(download).toBeDisabled();
    const message = 'Facility with ID facility-1 does not exist';
    pollWithTasks({
      ...queuedExport,
      status: TaskStatuses.FAILED,
      extra_metadata: { overall_error: [message] },
    });
    await jest.advanceTimersByTimeAsync(1000);
    expect(clearTask.mock.calls).toEqual([['/kolibri:core:task_clear/export']]);
    expect(notice).toHaveTextContent(message);
    expect(notice).toHaveAttribute('aria-live', 'polite');
    expect(exportControls.queryByRole('progressbar')).not.toBeInTheDocument();
    expect(notice).not.toHaveClass('visuallyhidden');
    expect(generate).toHaveFocus();
    expect(download).toBeDisabled();
    postTask.mockResolvedValueOnce({ data: retryExport });
    await user.click(generate);
    expect(await exportControls.findByRole('progressbar')).toBeInTheDocument();
    pollWithTasks({ ...retryExport, status: TaskStatuses.RUNNING });
    await jest.advanceTimersByTimeAsync(1000);
    expect(notice).toHaveTextContent(generatingCSV$());
    expect(generate).toHaveFocus();
  });

  it('queues only one export when Generate is clicked twice before the response', async () => {
    const user = await renderWithFakeTimers(store);
    let resolveEnqueue;
    postTask.mockReturnValueOnce(
      new Promise(resolve => {
        resolveEnqueue = resolve;
      }),
    );
    const generate = screen.getByRole('button', { name: generateCSV$() });
    await user.click(generate);
    await user.click(generate);
    expect(postTask).toHaveBeenCalledTimes(1);

    resolveEnqueue({ data: queuedExport });
    pollWithTasks({
      ...queuedExport,
      status: TaskStatuses.COMPLETED,
      extra_metadata: { filename: 'users.csv' },
    });
    await jest.advanceTimersByTimeAsync(1000);
    expect(screen.getByRole('button', { name: downloadCSV$() })).toBeEnabled();
    expect(screen.getByTestId('user-export-status')).toHaveTextContent(csvReady$());
  });

  it('keeps the existing CSV downloadable after a failed regeneration', async () => {
    fileInfo.mockResolvedValueOnce({ data: { user: '2024-10-27T03:33:20+00:00' } });
    const user = await renderWithFakeTimers(store);
    const download = screen.getByRole('button', { name: downloadCSV$() });
    expect(download).toBeEnabled();
    expect(screen.getByTestId('user-export-status')).toBeEmptyDOMElement();
    const regenerate = screen.getByRole('button', { name: regenerateCSV$() });
    const exportControls = within(regenerate.parentElement);
    await user.click(regenerate);
    expect(await exportControls.findByRole('progressbar')).toBeInTheDocument();

    pollWithTasks({ ...queuedExport, status: TaskStatuses.FAILED });
    await jest.advanceTimersByTimeAsync(1000);
    expect(screen.getByTestId('user-export-status')).toHaveTextContent(csvExportFailed$());
    expect(exportControls.queryByRole('progressbar')).not.toBeInTheDocument();
    expect(download).toBeEnabled();
  });

  it('keeps a summary regeneration tracked when the user export fails', async () => {
    const previousSummary = '2025-01-01T00:00:00Z';
    const newSummary = '2025-01-02T00:00:00Z';
    fileInfo.mockResolvedValueOnce({ data: { summary: previousSummary } });
    const user = await renderWithFakeTimers(store);
    const previousDownload = screen.getByRole('button', { name: download$() });
    const summaryControls = within(previousDownload.parentElement);

    const summaryExport = { ...queuedExport, id: 'summary', type: TaskTypes.EXPORTSUMMARYLOGCSV };
    postTask.mockResolvedValueOnce({ data: summaryExport });
    await user.click(summaryControls.getByRole('button', { name: generateLogButtonText$() }));
    await user.click(screen.getByRole('button', { name: submitText$() }));
    expect(await summaryControls.findByRole('progressbar')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: generateCSV$() }));

    const message = 'User CSV export failed';
    pollWithTasks(
      { ...summaryExport, status: TaskStatuses.RUNNING },
      {
        ...queuedExport,
        status: TaskStatuses.FAILED,
        extra_metadata: { overall_error: [message] },
      },
    );
    await jest.advanceTimersByTimeAsync(1000);
    expect(screen.getByTestId('user-export-status')).toHaveTextContent(message);
    expect(summaryControls.getByRole('progressbar')).toBeInTheDocument();

    fileInfo.mockResolvedValueOnce({ data: { summary: newSummary } });
    pollWithTasks({ ...summaryExport, status: TaskStatuses.COMPLETED });
    await jest.advanceTimersByTimeAsync(1000);
    expect(clearTask).toHaveBeenCalledWith('/kolibri:core:task_clear/summary');
    expect(summaryControls.queryByRole('progressbar')).not.toBeInTheDocument();
    expect(summaryControls.getByRole('button', { name: download$() })).toBeEnabled();
  });

  it.each(['session', 'summary'])(
    'announces a failed start of the %s log export and offers Generate log again',
    async logType => {
      const user = await renderWithFakeTimers(store);
      postTask.mockRejectedValueOnce({ response: { status: 503 } });
      await generateLog(user, logType);
      await jest.advanceTimersByTimeAsync(0);
      const status = screen.getByTestId(`${logType}-log-status`);
      expect(status).toHaveAttribute('aria-live', 'polite');
      expect(status).toHaveTextContent(logExportFailed$());
      const otherType = logType === 'session' ? 'summary' : 'session';
      expect(screen.getByTestId(`${otherType}-log-status`)).toBeEmptyDOMElement();

      postTask.mockResolvedValueOnce({ data: logExports[logType] });
      await generateLog(user, logType);
      expect(await logControls(logType).findByRole('progressbar')).toBeInTheDocument();
      expect(status).toBeEmptyDOMElement();
    },
  );

  it.each(['session', 'summary'])(
    'announces a second consecutive failed start of the %s log export',
    async logType => {
      const user = await renderWithFakeTimers(store);
      const status = screen.getByTestId(`${logType}-log-status`);
      postTask.mockRejectedValueOnce({ response: { status: 503 } });
      await generateLog(user, logType);
      await jest.advanceTimersByTimeAsync(0);
      expect(status).toHaveTextContent(logExportFailed$());

      const rejectRetry = holdNextStart();
      await generateLog(user, logType);
      expect(status).toBeEmptyDOMElement();
      rejectRetry({ response: { status: 503 } });
      await jest.advanceTimersByTimeAsync(0);
      expect(status).toHaveTextContent(logExportFailed$());
    },
  );

  it.each(['session', 'summary'])(
    'clears the failed start when polling finds the %s log export running',
    async logType => {
      const user = await renderWithFakeTimers(store);
      const status = screen.getByTestId(`${logType}-log-status`);
      postTask.mockRejectedValueOnce({ response: { status: 503 } });
      await generateLog(user, logType);
      await jest.advanceTimersByTimeAsync(0);
      expect(status).toHaveTextContent(logExportFailed$());

      pollWithTasks({ ...logExports[logType], status: TaskStatuses.RUNNING });
      await jest.advanceTimersByTimeAsync(1000);
      expect(logControls(logType).getByRole('progressbar')).toBeInTheDocument();
      expect(status).toBeEmptyDOMElement();
    },
  );

  it.each([
    ['without an earlier export', false],
    ['after an earlier successful export', true],
  ])('announces a second consecutive failed user export start %s', async (_, exportedBefore) => {
    const user = await renderWithFakeTimers(store);
    const status = screen.getByTestId('user-export-status');
    const generate = screen.getByRole('button', { name: generateCSV$() });
    if (exportedBefore) {
      await user.click(generate);
      pollWithTasks({
        ...queuedExport,
        status: TaskStatuses.COMPLETED,
        extra_metadata: { filename: 'users.csv' },
      });
      await jest.advanceTimersByTimeAsync(1000);
      expect(status).toHaveTextContent(csvReady$());
    }
    postTask.mockRejectedValueOnce({ response: { status: 503 } });
    await user.click(generate);
    await jest.advanceTimersByTimeAsync(0);
    expect(status).toHaveTextContent(csvExportFailed$());

    const rejectRetry = holdNextStart();
    await user.click(generate);
    expect(status).toBeEmptyDOMElement();
    rejectRetry({ response: { status: 503 } });
    await jest.advanceTimersByTimeAsync(0);
    expect(status).toHaveTextContent(csvExportFailed$());
  });

  it('announces failed session and summary log tasks and offers Generate log again', async () => {
    fileInfo.mockResolvedValueOnce({ data: { summary: '2025-01-01T00:00:00Z' } });
    const user = await renderWithFakeTimers(store);
    postTask
      .mockResolvedValueOnce({ data: logExports.session })
      .mockResolvedValueOnce({ data: logExports.summary });
    await generateLog(user, 'session');
    await generateLog(user, 'summary');
    for (const logType of ['session', 'summary']) {
      expect(await logControls(logType).findByRole('progressbar')).toBeInTheDocument();
    }

    const message = 'Error trying to write csv file';
    pollWithTasks(
      {
        ...logExports.session,
        status: TaskStatuses.FAILED,
        extra_metadata: { overall_error: [message] },
      },
      { ...logExports.summary, status: TaskStatuses.FAILED, extra_metadata: {} },
    );
    await jest.advanceTimersByTimeAsync(1000);

    expect(screen.getByTestId('session-log-status')).toHaveTextContent(message);
    expect(screen.getByTestId('summary-log-status')).toHaveTextContent(logExportFailed$());
    for (const logType of ['session', 'summary']) {
      const controls = logControls(logType);
      expect(controls.queryByRole('progressbar')).not.toBeInTheDocument();
      expect(controls.getByRole('button', { name: generateLogButtonText$() })).toBeEnabled();
    }
    expect(
      logControls('session').queryByRole('button', { name: download$() }),
    ).not.toBeInTheDocument();
    expect(logControls('summary').getByRole('button', { name: download$() })).toBeEnabled();
    expect(clearTask.mock.calls).toEqual([
      ['/kolibri:core:task_clear/session'],
      ['/kolibri:core:task_clear/summary'],
    ]);
  });
});
