import { fireEvent, render, screen, within } from '@testing-library/vue';
import '@testing-library/jest-dom';
import VueRouter from 'vue-router';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line import-x/named
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import SidePanelModal from 'kolibri-common/components/SidePanelModal';
import { enhancedQuizManagementStrings } from 'kolibri-common/strings/enhancedQuizManagementStrings';
import OverlayHeading from '../../../common/OverlayHeading';
import makeStore from '../../../../__tests__/utils/makeStore';
import { PageNames } from '../../../../constants';
import { coachStrings } from '../../../common/commonCoachStrings';
import SidePanelRecipientsSelector from '../../../common/assignments/SidePanelRecipientsSelector';
import LearnersSelectorSidePanel from '../../../common/assignments/SidePanelRecipientsSelector/LearnersSelectorSidePanel';
import SectionSidePanel from '../sidePanels/SectionSidePanel';
import CreateExamPage from '..';

jest.mock('kolibri/composables/useUser');
jest.mock('kolibri/urls');
jest.mock('kolibri/components/pages/NotificationsRoot/internal/PingbackNotificationResource');
jest.mock(
  'kolibri/components/pages/NotificationsRoot/internal/PingbackNotificationDismissedResource',
);
jest.mock('../../../../composables/useCoreCoach', () => {
  const useCoreCoach = jest.requireActual('../../../../composables/useCoreCoach').default;
  return (...args) => ({ ...useCoreCoach(...args), initClassInfo: jest.fn() });
});
jest.mock('../../../../composables/useQuizCreation', () => ({
  __esModule: true,
  default: () => {
    const { ref } = require('vue');
    return {
      quizHasChanged: ref(true),
      quiz: ref({
        title: 'Quiz 1',
        draft: false,
        learners_see_fixed_order: true,
        assignments: [],
        learner_ids: [],
      }),
      updateQuiz: jest.fn(),
      saveQuiz: jest.fn(),
      initializeQuiz: jest.fn(() => Promise.resolve()),
      allSectionsEmpty: ref(false),
      allSections: ref([{}]),
    };
  },
}));

const PanelStub = {
  render: h => h('h1', { attrs: { 'data-testid': 'panel' } }, [h(OverlayHeading)]),
};

const ROUTED_PANEL_NAME = 'Routed panel';
const RoutedPanel = {
  render: h => h(SidePanelModal, { props: { alignment: 'right', ariaLabel: ROUTED_PANEL_NAME } }),
};

const CLASS_ID = 'c'.repeat(32);

const PANEL_ROUTES = [
  { path: 'details', name: PageNames.QUIZ_SECTION_EDITOR, component: PanelStub },
  { path: 'section-order', name: PageNames.QUIZ_SECTION_ORDER, component: PanelStub },
];

async function renderCreateExamPage(
  routeName = PageNames.EXAM_CREATION_ROOT,
  panelRoutes = PANEL_ROUTES,
) {
  const store = makeStore();
  store.state.classSummary.id = CLASS_ID;
  store.state.classSummary.learnerMap = { l1: { id: 'l1', name: 'Learner 1' } };
  const router = new VueRouter({
    routes: [
      {
        path: '/:classId/quizzes/:quizId/edit/:sectionIndex',
        name: PageNames.EXAM_CREATION_ROOT,
        component: CreateExamPage,
        children: panelRoutes,
      },
      { path: '/:classId/quizzes', name: PageNames.EXAMS_ROOT },
    ],
  });
  await router.push({
    name: routeName,
    params: { classId: CLASS_ID, quizId: 'new', sectionIndex: '0' },
  });
  render({ template: '<router-view />' }, { store, routes: router });
  await global.flushPromises();
  return router;
}

async function openRecipientsPanel() {
  await fireEvent.click(screen.getByText(coachStrings.groupsAndLearnersLabel$()));
  await fireEvent.click(screen.getByText(SidePanelRecipientsSelector.$trs.selectAction.message));
  await global.flushPromises();
}

const EDIT_SECTION_ORDER = `${coreStrings.editAction$()} - ${enhancedQuizManagementStrings.sectionOrderLabel$()}`;

async function waitForFocusMoves() {
  await global.flushPromises();
  await new Promise(resolve => setTimeout(resolve, 50));
}

// Leaving with unsaved changes opens the close confirmation.
async function leavePage(router) {
  await router.push({ name: PageNames.EXAMS_ROOT, params: { classId: CLASS_ID } }).catch(() => {});
  await global.flushPromises();
}

function expectConfirmationIsTheOnlyActiveModal() {
  const confirmation = screen.getByRole('dialog', {
    name: coachStrings.closeConfirmationTitle$(),
  });
  const activeModals = [...document.querySelectorAll('[aria-modal="true"]')].filter(
    modal => !modal.closest('[inert]'),
  );
  expect(confirmation.closest('[inert]')).toBeNull();
  expect(activeModals.every(modal => modal.contains(confirmation))).toBe(true);
  return confirmation;
}

describe('CreateExamPage', () => {
  beforeEach(() => {
    useUser.mockImplementation(() => useUserMock({ isCoach: true }));
  });

  it("leaves a routed side panel's heading as the only h1", async () => {
    await renderCreateExamPage(PageNames.QUIZ_SECTION_EDITOR);
    const headings = screen.queryAllByRole('heading', { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveAttribute('data-testid', 'panel');
    expect(document.title).toBe('Create new quiz - Kolibri');
  });

  it('returns focus to the section order control when its side panel closes', async () => {
    await renderCreateExamPage(PageNames.EXAM_CREATION_ROOT, [
      {
        path: 'details',
        name: PageNames.QUIZ_SECTION_SIDE_PANEL,
        component: SectionSidePanel,
        meta: { panel: true },
        children: [
          {
            path: 'section-order',
            name: PageNames.QUIZ_SECTION_ORDER,
            component: { render: h => h('button', 'Order item') },
          },
        ],
      },
    ]);
    const control = screen.getByText(EDIT_SECTION_ORDER).closest('a, button');
    control.focus();
    await fireEvent.click(control);
    await waitForFocusMoves();
    await fireEvent.click(
      within(document.querySelector('.side-panel')).getByRole('button', {
        name: coreStrings.closeAction$(),
      }),
    );
    await waitForFocusMoves();
    expect(control).toHaveFocus();
  });

  // A browser fires a button's click on Enter keydown, and the keyup on whatever has focus then.
  async function pressEnter(element) {
    await fireEvent.keyDown(element, { key: 'Enter', keyCode: 13 });
    await fireEvent.click(element);
    await waitForFocusMoves();
    await fireEvent.keyUp(document.activeElement, { key: 'Enter', keyCode: 13 });
    await waitForFocusMoves();
  }

  function sidePanelButton(name) {
    return within(document.querySelector('.side-panel')).getByRole('button', { name });
  }

  it.each([
    ['Escape', () => fireEvent.keyUp(document.activeElement, { key: 'Escape', keyCode: 27 })],
    ['Save', () => fireEvent.click(sidePanelButton(coreStrings.saveAction$()))],
    ['Enter on Save', () => pressEnter(sidePanelButton(coreStrings.saveAction$()))],
    ['Enter on Close', () => pressEnter(sidePanelButton(coreStrings.closeAction$()))],
  ])('returns focus to the recipients link when %s closes its panel', async (_, close) => {
    await renderCreateExamPage();
    await fireEvent.click(screen.getByText(coachStrings.groupsAndLearnersLabel$()));
    const link = screen
      .getByText(SidePanelRecipientsSelector.$trs.selectAction.message)
      .closest('a');
    link.focus();
    await fireEvent.keyDown(link, { key: 'Enter', keyCode: 13 });
    await fireEvent.keyUp(link, { key: 'Enter', keyCode: 13 });
    await waitForFocusMoves();
    expect(document.querySelector('.side-panel')).toBeInTheDocument();
    await close();
    await waitForFocusMoves();
    expect(document.querySelector('.side-panel')).not.toBeInTheDocument();
    expect(link).toHaveFocus();
  });

  it('keeps the close confirmation out from behind the open recipients panel', async () => {
    const router = await renderCreateExamPage();
    await openRecipientsPanel();
    expect(
      screen.getByRole('dialog', {
        name: LearnersSelectorSidePanel.$trs.selectGroupsAndIndividualLearnersTitle.message,
      }),
    ).toBeInTheDocument();
    await leavePage(router);
    const confirmation = expectConfirmationIsTheOnlyActiveModal();
    await fireEvent.click(
      within(confirmation).getByRole('button', { name: coreStrings.cancelAction$() }),
    );
    expect(document.querySelector('[inert]')).toBeNull();
  });

  it('keeps the close confirmation out from behind a routed side panel', async () => {
    const router = await renderCreateExamPage(PageNames.QUIZ_SECTION_EDITOR, [
      { path: 'details', name: PageNames.QUIZ_SECTION_EDITOR, component: RoutedPanel },
      { path: 'section-order', name: PageNames.QUIZ_SECTION_ORDER, component: PanelStub },
    ]);
    expect(screen.getByRole('dialog', { name: ROUTED_PANEL_NAME })).toBeInTheDocument();
    await leavePage(router);
    expectConfirmationIsTheOnlyActiveModal();
  });

  it('leaves the page reachable behind the close confirmation with no panel open', async () => {
    await leavePage(await renderCreateExamPage());
    expect(
      screen.getByRole('dialog', { name: coachStrings.closeConfirmationTitle$() }),
    ).toBeInTheDocument();
    expect(document.querySelector('[inert]')).toBeNull();
  });

  describe('without a title conflict', () => {
    let consoleError;
    beforeEach(() => {
      consoleError = jest.spyOn(console, 'error').mockImplementation(() => {});
    });
    afterEach(() => {
      consoleError.mockRestore();
    });

    it('opens the close confirmation over a routed side panel without a title conflict', async () => {
      await leavePage(await renderCreateExamPage(PageNames.QUIZ_SECTION_EDITOR));
      expect(screen.getByTestId('panel')).toBeInTheDocument();
      expect(consoleError).not.toHaveBeenCalled();
    });

    it('opens the close confirmation over the recipients panel without a title conflict', async () => {
      const router = await renderCreateExamPage();
      await openRecipientsPanel();
      await leavePage(router);
      expect(screen.getByText(coachStrings.closeConfirmationTitle$())).toBeInTheDocument();
      expect(consoleError).not.toHaveBeenCalled();
      expect(document.title).toBe('Create new quiz - Kolibri');
    });

    it('keeps the recipients panel open across a routed side panel without a title conflict', async () => {
      const router = await renderCreateExamPage();
      await openRecipientsPanel();
      await router.push({ name: PageNames.QUIZ_SECTION_EDITOR });
      await global.flushPromises();
      expect(
        screen.getAllByRole('heading', { level: 1 }).filter(h => !h.closest('[inert]')),
      ).toEqual([screen.getByTestId('panel')]);
      await router.push({ name: PageNames.EXAM_CREATION_ROOT });
      await global.flushPromises();
      const headings = screen.queryAllByRole('heading', { level: 1 });
      expect(headings).toHaveLength(1);
      expect(headings[0]).toHaveTextContent(
        LearnersSelectorSidePanel.$trs.selectGroupsAndIndividualLearnersTitle.message,
      );
      expect(consoleError).not.toHaveBeenCalled();
      expect(document.title).toBe('Create new quiz - Kolibri');
    });
  });
});
