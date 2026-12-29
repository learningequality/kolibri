import { render, screen, fireEvent } from '@testing-library/vue';
import { selectKSelectOption } from 'testUtils'; // eslint-disable-line
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { LearningActivities } from 'kolibri/constants';
import { coachStrings } from '../../commonCoachStrings';
import { PageNames } from '../../../../constants';
import { nStrings } from '../notificationStrings';
import makeStore from '../../../../__tests__/utils/makeStore';
import ActivityList from '../ActivityList';

const PROGRESS_TYPE = 'Progress type';
const RESOURCE_TYPE = 'Resource type';
const watch = () => coreStrings.$tr('watch');
const explore = () => coreStrings.$tr('explore');
const create = () => coreStrings.$tr('create');
const started = () => coachStrings.$tr('startedLabel');
const completed = () => coreStrings.$tr('completedLabel');
const NO_ACTIVITY = 'No activity in this classroom';
const showMore = () => coreStrings.$tr('showMoreAction');
const learner1Started = () =>
  nStrings.$tr('individualStarted', {
    learnerName: 'Learner 1',
    itemName: 'Lesson 1',
  });
const learner3Completed = () =>
  nStrings.$tr('individualCompleted', {
    learnerName: 'Learner 3',
    itemName: 'Lesson 3',
  });
const LESSON_2 = /Lesson 2/;
const routes = Object.values(PageNames).map(name => ({ name, path: `/${name}` }));

const makeNotification = (id, overrides = {}) => ({
  id,
  lesson_id: 'lesson_1',
  object: 'Lesson',
  event: 'Started',
  resource: { type: 'video', learning_activities: [] },
  assignment: { name: `Lesson ${id}`, type: 'Lesson' },
  collection: { name: 'Class', type: 'classroom', id: 'classroom_id_test' },
  learnerSummary: { firstUserId: `learner_${id}`, firstUserName: `Learner ${id}`, total: 1 },
  assignment_collections: [],
  ...overrides,
});

const makeResourceNotification = (id, learningActivities) =>
  makeNotification(id, {
    object: 'Resource',
    course_session_id: 'course_session_1',
    classroom_id: 'classroom_id_test',
    resource: { name: `Resource ${id}`, type: 'video', learning_activities: learningActivities },
  });

const resourceCardName = id =>
  nStrings.$tr('individualStarted', { learnerName: `Learner ${id}`, itemName: `Resource ${id}` });

async function openSelect(label) {
  await fireEvent.click(
    screen.getByText(label, { selector: '.ui-select-label-text' }).closest('.ui-select-label'),
  );
}

const optionFor = async label =>
  (await screen.findByText(label, { selector: '.ui-select-option-basic' })).closest(
    '.ui-select-option',
  );

function renderComponent({ notifications = [], moreResults = false, props = {} } = {}) {
  const fetchMore = jest.fn(() => Promise.resolve(moreResults));
  const store = makeStore({
    coachNotifications: {
      namespaced: true,
      state: { currentClassroomId: 'classroom_id_test', notifications: [] },
      actions: { moreNotificationsForClass: fetchMore },
      getters: { allNotifications: () => notifications },
    },
  });
  store.state.classSummary.lessonMap = { lesson_1: { groups: [] } };

  const utils = render(ActivityList, { store, routes, props });
  return { ...utils, fetchMore };
}

describe('ActivityList', () => {
  it('loads notifications when first shown', async () => {
    const { fetchMore } = renderComponent();
    await global.flushPromises();
    expect(fetchMore).toHaveBeenCalledTimes(1);
  });

  it('shows the empty message when there are no notifications', async () => {
    renderComponent({ props: { noActivityString: NO_ACTIVITY } });
    expect(await screen.findByText(NO_ACTIVITY)).toBeInTheDocument();
  });

  it('lists notifications but hides "Answered" ones', async () => {
    renderComponent({
      notifications: [makeNotification('1'), makeNotification('2', { event: 'Answered' })],
      props: { noActivityString: NO_ACTIVITY },
    });
    await global.flushPromises();
    expect(screen.getByRole('link', { name: learner1Started() })).toBeInTheDocument();
    expect(screen.queryByText(LESSON_2)).not.toBeInTheDocument();
    expect(screen.queryByText(NO_ACTIVITY)).not.toBeInTheDocument();
  });

  it('shows a "Show more" button that loads the next page when there are more results', async () => {
    const { fetchMore } = renderComponent({ moreResults: true });
    const button = await screen.findByRole('button', { name: showMore() });
    await fireEvent.click(button);
    expect(fetchMore).toHaveBeenCalledTimes(2);
  });

  it('does not show a "Show more" button when there are no more results', async () => {
    renderComponent({ moreResults: false });
    await global.flushPromises();
    expect(screen.queryByRole('button', { name: showMore() })).not.toBeInTheDocument();
  });

  it('hides the "Show more" button once a filter is applied', async () => {
    renderComponent({
      notifications: [makeNotification('1')],
      moreResults: true,
    });
    await screen.findByRole('button', { name: showMore() });

    await selectKSelectOption('Progress type', 'Started');

    expect(screen.queryByRole('button', { name: showMore() })).not.toBeInTheDocument();
  });

  it('hides cards that do not match the selected filter', async () => {
    renderComponent({
      notifications: [makeNotification('1'), makeNotification('3', { event: 'Completed' })],
    });
    const startedCard = await screen.findByRole('link', { name: learner1Started() });
    const completedCard = screen.getByRole('link', { name: learner3Completed() });

    await selectKSelectOption('Progress type', 'Started');

    expect(startedCard).toBeVisible();
    expect(completedCard).not.toBeVisible();
  });

  it('disables filter options that no notification matches', async () => {
    renderComponent({ notifications: [makeNotification('1')] });
    await global.flushPromises();

    await openSelect(PROGRESS_TYPE);

    expect(await optionFor(started())).not.toHaveClass('is-disabled');
    expect(await optionFor(completed())).toHaveClass('is-disabled');
  });

  describe('resource type filter', () => {
    function renderResourceNotifications() {
      renderComponent({
        notifications: [
          makeResourceNotification('1', [LearningActivities.WATCH]),
          makeResourceNotification('2', [LearningActivities.WATCH, LearningActivities.EXPLORE]),
          makeResourceNotification('3', [LearningActivities.READ]),
          makeNotification('4'),
        ],
      });
      return Promise.all(
        ['1', '2', '3'].map(id => screen.findByRole('link', { name: resourceCardName(id) })),
      );
    }

    it('shows every notification whose resource has the chosen activity', async () => {
      const [watchCard, watchExploreCard, readCard] = await renderResourceNotifications();

      await selectKSelectOption(RESOURCE_TYPE, watch());

      expect(watchCard).toBeVisible();
      expect(watchExploreCard).toBeVisible();
      expect(readCard).not.toBeVisible();
    });

    it("matches an activity that is not the resource's first", async () => {
      const [watchCard, watchExploreCard, readCard] = await renderResourceNotifications();

      await selectKSelectOption(RESOURCE_TYPE, explore());

      expect(watchCard).not.toBeVisible();
      expect(watchExploreCard).toBeVisible();
      expect(readCard).not.toBeVisible();
    });

    it('disables activities that no notification has', async () => {
      await renderResourceNotifications();

      await openSelect(RESOURCE_TYPE);

      expect(await optionFor(explore())).not.toHaveClass('is-disabled');
      expect(await optionFor(create())).toHaveClass('is-disabled');
    });
  });
});
