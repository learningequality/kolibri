import { render, screen } from '@testing-library/vue';
import { createTranslator } from 'kolibri/utils/i18n';
import FacilityNameAndSyncStatus from '../index';
import { now } from 'kolibri/utils/serverClock';

jest.mock('kolibri/utils/serverClock', () => ({
  now: jest.fn(),
}));

const { neverSynced$, syncFailed$, lastSync$, $formatRelative } = createTranslator(
  FacilityNameAndSyncStatus.name,
  FacilityNameAndSyncStatus.$trs,
);

const fixedNow = new Date('2022-06-26T13:00:00Z');

function expectLastSyncedAt(datetime) {
  const relativeTime = $formatRelative(datetime, { now: fixedNow });
  expect(screen.getByText(lastSync$({ relativeTime }))).toBeInTheDocument();
}

const createFacility = overrides => ({
  name: 'Test facility',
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

    expect(screen.getByText('Test facility')).toBeInTheDocument();
    expect(screen.getByText(neverSynced$())).toBeInTheDocument();
  });

  it('shows a failed status instead of never-synced when the sync task fails', () => {
    renderComponent({ syncTaskHasFailed: true });

    expect(screen.getByText(syncFailed$())).toBeInTheDocument();
    expect(screen.queryByText(neverSynced$())).not.toBeInTheDocument();
  });

  it('shows a failed status when the most recent sync attempt failed', () => {
    renderComponent({
      facility: createFacility({
        last_successful_sync: '2022-04-21T16:00:00Z',
        last_failed_sync: '2022-06-25T13:00:00Z',
      }),
    });

    expect(screen.getByText(syncFailed$())).toBeInTheDocument();
    expectLastSyncedAt('2022-04-21T16:00:00Z');
  });

  it('does not show a failed status when the last successful sync is more recent', () => {
    renderComponent({
      facility: createFacility({
        last_successful_sync: '2022-06-25T13:00:00Z',
        last_failed_sync: '2022-04-21T16:00:00Z',
      }),
    });

    expect(screen.queryByText(syncFailed$())).not.toBeInTheDocument();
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

    expect(screen.getByText(syncFailed$())).toBeInTheDocument();
    expectLastSyncedAt('2022-06-25T13:00:00Z');
  });
});
