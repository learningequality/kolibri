import { render, screen } from '@testing-library/vue';
import { createTranslator } from 'kolibri/utils/i18n';
import { now } from 'kolibri/utils/serverClock';
import FacilityNameAndSyncStatus from '../index';

jest.mock('kolibri/utils/serverClock', () => ({
  now: jest.fn(),
}));

const { neverSynced$, syncFailed$, lastSync$, $formatRelative } = createTranslator(
  FacilityNameAndSyncStatus.name,
  FacilityNameAndSyncStatus.$trs,
);

const fixedNow = new Date('2022-06-26T13:00:00Z');
const FACILITY_NAME = 'Test facility';

function expectLastSyncedAt(datetime) {
  const relativeTime = $formatRelative(datetime, { now: fixedNow });
  expect(screen.getByTestId('last-synced')).toHaveTextContent(lastSync$({ relativeTime }));
}

const createFacility = overrides => ({
  name: FACILITY_NAME,
  dataset: { registered: false },
  last_successful_sync: null,
  last_failed_sync: null,
  ...overrides,
});

const renderComponent = props =>
  render(FacilityNameAndSyncStatus, {
    props: {
      facility: createFacility(),
      goToRoute: {},
      ...props,
    },
  });

describe('FacilityNameAndSyncStatus', () => {
  beforeEach(() => {
    now.mockReturnValue(fixedNow);
  });

  it('shows the facility name and never-synced status when there is no sync history', () => {
    renderComponent();

    expect(screen.getByRole('heading', { level: 2, name: FACILITY_NAME })).toBeInTheDocument();
    expect(screen.getByTestId('sync-status')).toHaveTextContent(neverSynced$());
  });

  it('shows a failed status instead of never-synced when the sync task fails', () => {
    renderComponent({ syncTaskHasFailed: true });

    expect(screen.getByTestId('sync-status')).toHaveTextContent(syncFailed$());
    expect(screen.getByTestId('sync-status')).not.toHaveTextContent(neverSynced$());
  });

  it('shows a failed status when the most recent sync attempt failed', () => {
    renderComponent({
      facility: createFacility({
        last_successful_sync: '2022-04-21T16:00:00Z',
        last_failed_sync: '2022-06-25T13:00:00Z',
      }),
    });

    expect(screen.getByTestId('sync-status')).toHaveTextContent(syncFailed$());
    expectLastSyncedAt('2022-04-21T16:00:00Z');
  });

  it('does not show a failed status when the last successful sync is more recent', () => {
    renderComponent({
      facility: createFacility({
        last_successful_sync: '2022-06-25T13:00:00Z',
        last_failed_sync: '2022-04-21T16:00:00Z',
      }),
    });

    expect(screen.queryByTestId('sync-status')).not.toBeInTheDocument();
    expectLastSyncedAt('2022-06-25T13:00:00Z');
  });

  it('shows a failed status when the sync task fails despite a more recent successful sync', () => {
    renderComponent({
      facility: createFacility({
        last_successful_sync: '2022-06-25T13:00:00Z',
        last_failed_sync: '2022-04-21T16:00:00Z',
      }),
      syncTaskHasFailed: true,
    });

    expect(screen.getByTestId('sync-status')).toHaveTextContent(syncFailed$());
    expectLastSyncedAt('2022-06-25T13:00:00Z');
  });
});
