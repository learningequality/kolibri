import { nextTick } from 'vue';
import { render, screen, fireEvent, within } from '@testing-library/vue';
import '@testing-library/jest-dom';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { coursesStrings } from 'kolibri-common/strings/coursesStrings';
import LearnerSidePanel from '../LearnerSidePanel.vue';

const {
  noProgressLabel$,
  testNotSubmittedLabel$,
  hasntStartedUnitsLabel$,
  strugglingWithObjectivesPrefixLabel$,
  strugglingWithObjectivesSuffixLabel$,
  onTrackWithObjectivesPrefixLabel$,
  onTrackWithObjectivesSuffixLabel$,
  xOfYCorrectLabel$,
  individualLoPerformanceLabel$,
  learningObjectiveLabel$,
  questionsCorrectLabel$,
} = coursesStrings;

const { closeAction$ } = coreStrings;

const LEARNING_OBJECTIVES = {
  'lo-1': { id: 'lo-1', text: 'Objective 1', num_questions: 4 },
  'lo-2': { id: 'lo-2', text: 'Objective 2', num_questions: 4 },
};

const LEARNER = { id: 'user-1', name: 'Alice', username: 'alice', groups: [] };

const UNIT_TITLE = 'Unit 3: Fractions (Post-test results)';

function makePrefetchedData({ scores = {}, started = [], activeTestType = 'pre' } = {}) {
  const testReport = testType =>
    testType === activeTestType
      ? { status: 'closed', scores, started }
      : { status: 'not_activated', scores: {}, started: [] };
  return {
    activeTestType,
    activeTestStatus: 'closed',
    learnersWithGroups: [],
    reportData: {
      learning_objectives: Object.values(LEARNING_OBJECTIVES),
      pre_test: testReport('pre'),
      post_test: testReport('post'),
    },
  };
}

// AccordionItem opens its default section after mounting
async function renderComponent({ prefetchedData, ...props } = {}) {
  const result = render(LearnerSidePanel, {
    props: {
      learner: LEARNER,
      unitReports: [{ id: 'unit-1', title: UNIT_TITLE, prefetchedData }],
      ...props,
    },
  });
  await nextTick();
  return result;
}

describe('LearnerSidePanel', () => {
  describe('empty state', () => {
    it('shows empty state heading when learner has no scores', async () => {
      await renderComponent({ prefetchedData: makePrefetchedData({ scores: {} }) });
      expect(
        screen.getByRole('heading', { level: 3, name: noProgressLabel$() }),
      ).toBeInTheDocument();
    });

    it('shows empty state description with learner name', async () => {
      await renderComponent({ prefetchedData: makePrefetchedData({ scores: {} }) });
      const emptyState = document.querySelector('.empty-state');
      expect(
        within(emptyState).getByText(hasntStartedUnitsLabel$({ name: LEARNER.name })),
      ).toBeInTheDocument();
    });

    it('does not show LO rows in empty state', async () => {
      await renderComponent({ prefetchedData: makePrefetchedData({ scores: {} }) });
      expect(screen.queryByText(LEARNING_OBJECTIVES['lo-1'].text)).not.toBeInTheDocument();
    });
  });

  describe('header', () => {
    it('shows learner name', async () => {
      const scores = { 'user-1': { 'lo-1': 4, 'lo-2': 4 } };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });
      expect(screen.getByRole('heading', { level: 1, name: LEARNER.name })).toBeInTheDocument();
    });
  });

  describe('unit sections', () => {
    const EARLIER_UNIT_TITLE = 'Unit 1: Counting (Post-test results)';
    const EARLIER_LO = { id: 'lo-0', text: 'Earlier objective', num_questions: 2 };

    function earlierUnitData(scores, started) {
      const data = makePrefetchedData({ scores, started, activeTestType: 'post' });
      data.reportData.learning_objectives = [EARLIER_LO];
      return data;
    }

    function unitTable(title) {
      return screen.queryByRole('table', {
        name: [title, individualLoPerformanceLabel$()].join(' '),
      });
    }

    function unitSection(title) {
      const button = screen.getByRole('button', { name: title });
      return document.getElementById(button.getAttribute('aria-controls'));
    }

    async function renderUnits(earlierScores, earlierStarted) {
      const scores = { 'user-1': { 'lo-1': 4, 'lo-2': 4 } };
      return renderComponent({
        unitReports: [
          {
            id: 'unit-0',
            title: EARLIER_UNIT_TITLE,
            prefetchedData: earlierUnitData(earlierScores, earlierStarted),
          },
          { id: 'unit-1', title: UNIT_TITLE, prefetchedData: makePrefetchedData({ scores }) },
        ],
      });
    }

    it('shows a section for each unit with only the last one open', async () => {
      await renderUnits({ 'user-1': { 'lo-0': 1 } });
      expect(screen.getByRole('button', { name: EARLIER_UNIT_TITLE })).not.toHaveAttribute(
        'aria-expanded',
        'true',
      );
      expect(screen.getByRole('button', { name: UNIT_TITLE })).toHaveAttribute(
        'aria-expanded',
        'true',
      );
      expect(
        within(unitTable(UNIT_TITLE)).getByRole('cell', { name: LEARNING_OBJECTIVES['lo-1'].text }),
      ).toBeInTheDocument();
      expect(unitTable(EARLIER_UNIT_TITLE)).not.toBeInTheDocument();
    });

    it("shows an earlier unit's objectives when its section is opened", async () => {
      await renderUnits({ 'user-1': { 'lo-0': 1 } });
      await fireEvent.click(screen.getByRole('button', { name: EARLIER_UNIT_TITLE }));
      expect(
        within(unitTable(EARLIER_UNIT_TITLE)).getByRole('cell', { name: EARLIER_LO.text }),
      ).toBeInTheDocument();
    });

    it("names each unit's table with the unit title", async () => {
      await renderUnits({ 'user-1': { 'lo-0': 1 } });
      await fireEvent.click(screen.getByRole('button', { name: EARLIER_UNIT_TITLE }));
      for (const title of [EARLIER_UNIT_TITLE, UNIT_TITLE]) {
        const name = [title, individualLoPerformanceLabel$()].join(' ');
        expect(screen.getByRole('table', { name })).toBeInTheDocument();
      }
    });

    it('shows no progress in a unit the learner has no results for', async () => {
      await renderUnits({}, ['user-2']);
      await fireEvent.click(screen.getByRole('button', { name: EARLIER_UNIT_TITLE }));
      expect(unitSection(EARLIER_UNIT_TITLE)).toHaveTextContent(noProgressLabel$());
      expect(unitTable(EARLIER_UNIT_TITLE)).not.toBeInTheDocument();
    });

    it('shows units for a learner who has only started a test', async () => {
      await renderComponent({ prefetchedData: makePrefetchedData({ started: [LEARNER.id] }) });
      expect(
        screen.queryByRole('heading', { level: 3, name: noProgressLabel$() }),
      ).not.toBeInTheDocument();
      const section = unitSection(UNIT_TITLE);
      expect(section).toHaveTextContent(testNotSubmittedLabel$());
      expect(section).not.toHaveTextContent(noProgressLabel$());
    });

    it('shows units for a learner who submitted the pre-test once the post-test opens', async () => {
      const prefetchedData = makePrefetchedData({ activeTestType: 'post' });
      prefetchedData.reportData.post_test.status = 'open';
      prefetchedData.reportData.pre_test = {
        status: 'closed',
        scores: { [LEARNER.id]: { 'lo-1': 4, 'lo-2': 4 } },
        started: [],
      };
      await renderComponent({ prefetchedData });
      expect(
        screen.queryByRole('heading', { level: 3, name: noProgressLabel$() }),
      ).not.toBeInTheDocument();
      expect(unitSection(UNIT_TITLE)).toHaveTextContent(noProgressLabel$());
    });
  });

  describe('warning banner', () => {
    it('shows warning banner with count when learner has struggling LOs', async () => {
      // lo-1: 2/4 = 50% (< 80%), lo-2: 2/4 = 50% (< 80%) → struggling count = 2
      const scores = { 'user-1': { 'lo-1': 2, 'lo-2': 2 } };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });
      const banner = document.querySelector('.warning-banner');
      expect(banner).toBeTruthy();
      expect(within(banner).getByText(strugglingWithObjectivesPrefixLabel$())).toBeInTheDocument();
      expect(
        within(banner).getByText(strugglingWithObjectivesSuffixLabel$({ count: 2 })),
      ).toBeInTheDocument();
    });

    it('shows warning for just one struggling LO', async () => {
      // lo-1: 4/4 = 100% (not struggling), lo-2: 2/4 = 50% (< 80%, struggling) → count = 1
      const scores = { 'user-1': { 'lo-1': 4, 'lo-2': 2 } };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });
      const banner = document.querySelector('.warning-banner');
      expect(banner).toBeTruthy();
      expect(within(banner).getByText(strugglingWithObjectivesPrefixLabel$())).toBeInTheDocument();
      expect(
        within(banner).getByText(strugglingWithObjectivesSuffixLabel$({ count: 1 })),
      ).toBeInTheDocument();
    });

    it('shows warning banner for learner with no LO scores (all ratios = 0)', async () => {
      // Learner has a scores entry but no LO keys → all ratios are 0 → all 2 LOs struggling
      const scores = { 'user-1': {} };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });
      const banner = document.querySelector('.warning-banner');
      expect(banner).toBeTruthy();
      expect(within(banner).getByText(strugglingWithObjectivesPrefixLabel$())).toBeInTheDocument();
      expect(
        within(banner).getByText(strugglingWithObjectivesSuffixLabel$({ count: 2 })),
      ).toBeInTheDocument();
    });

    it('does not show warning banner when all LOs are at or above 80%', async () => {
      // lo-1: 4/4 = 100%, lo-2: 4/4 = 100% → no struggling
      const scores = { 'user-1': { 'lo-1': 4, 'lo-2': 4 } };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });
      expect(document.querySelector('.warning-banner')).toBeNull();
    });

    it('does not show warning banner at exactly 80% per LO', async () => {
      // 80% boundary: lo-1: 4/5 = 80% (not struggling), lo-2: 4/5 = 80% (not struggling)
      const prefetchedData = {
        activeTestType: 'pre',
        activeTestStatus: 'closed',
        learnersWithGroups: [],
        reportData: {
          learning_objectives: [
            { id: 'lo-1', text: 'LO 1', num_questions: 5 },
            { id: 'lo-2', text: 'LO 2', num_questions: 5 },
          ],
          pre_test: { status: 'closed', scores: { 'user-1': { 'lo-1': 4, 'lo-2': 4 } } },
          post_test: { status: 'not_activated', scores: {} },
        },
      };
      await renderComponent({ prefetchedData });
      expect(document.querySelector('.warning-banner')).toBeNull();
    });

    it('shows on-track banner when all LOs are at or above 80%', async () => {
      // lo-1: 4/4 = 100%, lo-2: 4/4 = 100% → on track with 2 LOs
      const scores = { 'user-1': { 'lo-1': 4, 'lo-2': 4 } };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });
      const banner = document.querySelector('.success-banner');
      expect(banner).toBeTruthy();
      expect(within(banner).getByText(onTrackWithObjectivesPrefixLabel$())).toBeInTheDocument();
      expect(
        within(banner).getByText(onTrackWithObjectivesSuffixLabel$({ count: 2 })),
      ).toBeInTheDocument();
    });
  });

  describe('LO section', () => {
    it('shows section heading', async () => {
      const scores = { 'user-1': { 'lo-1': 3, 'lo-2': 2 } };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });
      const loSection = screen.getByTestId('lo-section');
      expect(within(loSection).getByText(individualLoPerformanceLabel$())).toBeInTheDocument();
    });

    it('shows column headers', async () => {
      const scores = { 'user-1': { 'lo-1': 3, 'lo-2': 2 } };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });
      const columnHeaders = screen.getAllByRole('columnheader');
      expect(columnHeaders[0]).toHaveTextContent(learningObjectiveLabel$());
      expect(columnHeaders[1]).toHaveTextContent(questionsCorrectLabel$());
    });

    it('shows correct count and total for each LO via aria-label', async () => {
      // lo-1: 3/4 correct, lo-2: 2/4 correct
      const scores = { 'user-1': { 'lo-1': 3, 'lo-2': 2 } };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });
      // aria-labels on score spans contain the full "X of Y correct" string
      expect(
        document.querySelector(`[aria-label="${xOfYCorrectLabel$({ correct: 3, total: 4 })}"]`),
      ).toBeTruthy();
      expect(
        document.querySelector(`[aria-label="${xOfYCorrectLabel$({ correct: 2, total: 4 })}"]`),
      ).toBeTruthy();
    });

    it('sorts LOs by score ascending (lowest first)', async () => {
      // lo-1: 4/4 = 100%, lo-2: 1/4 = 25% → lo-2 appears first
      const scores = { 'user-1': { 'lo-1': 4, 'lo-2': 1 } };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });

      const loSection = screen.getByTestId('lo-section');
      const allRows = within(loSection).getAllByRole('row');

      // lo-2 (25%) should appear before lo-1 (100%)
      expect(within(allRows[1]).getByText(LEARNING_OBJECTIVES['lo-2'].text)).toBeInTheDocument();
      expect(within(allRows[2]).getByText(LEARNING_OBJECTIVES['lo-1'].text)).toBeInTheDocument();
    });

    it('shows a partial-credit sum rounded to three decimals', async () => {
      const scores = { 'user-1': { 'lo-1': 1.3333333330000001, 'lo-2': 0 } };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });
      const loSection = screen.getByTestId('lo-section');
      const scoreCell = within(within(loSection).getAllByRole('row')[2]).getAllByRole('cell')[1];
      expect(scoreCell).toHaveTextContent('1.333');
      expect(scoreCell).not.toHaveTextContent('1.3333');
    });

    it('shows 0 correct for LOs the learner did not answer', async () => {
      // learner answered lo-1 but not lo-2
      const scores = { 'user-1': { 'lo-1': 3 } };
      await renderComponent({ prefetchedData: makePrefetchedData({ scores }) });
      expect(
        document.querySelector(`[aria-label="${xOfYCorrectLabel$({ correct: 0, total: 4 })}"]`),
      ).toBeTruthy();
    });
  });

  describe('close button', () => {
    it('emits close when close button is clicked', async () => {
      const scores = { 'user-1': { 'lo-1': 4, 'lo-2': 4 } };
      const { emitted } = await renderComponent({
        prefetchedData: makePrefetchedData({ scores }),
      });
      await fireEvent.click(screen.getByRole('button', { name: closeAction$() }));
      expect(emitted().close).toBeTruthy();
    });
  });
});
