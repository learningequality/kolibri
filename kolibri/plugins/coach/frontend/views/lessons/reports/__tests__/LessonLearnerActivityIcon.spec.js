import { render, screen } from '@testing-library/vue';
import '@testing-library/jest-dom';
import VueRouter from 'vue-router';
import LearningActivities from 'kolibri-constants/labels/LearningActivities';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line import-x/named
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { iconsIn } from '../../../../__tests__/utils/stubKIcon';
import makeStore from '../../../../__tests__/utils/makeStore';
import store from '../../../../store';
import { PageNames } from '../../../../constants';
import LessonLearnerPage from '../LessonLearnerPage';

jest.mock('kolibri/composables/useUser');
jest.mock('kolibri-common/composables/usePageLoading');
jest.mock('kolibri/components/pages/NotificationsRoot/internal/PingbackNotificationResource');
jest.mock(
  'kolibri/components/pages/NotificationsRoot/internal/PingbackNotificationDismissedResource',
);
jest.mock('kolibri/router', () => ({
  getRoute: (name, params, query) => ({ name, params, query }),
}));
jest.mock('../../../../composables/fetchClassSyncStatus');
jest.mock('../../../../composables/useCoreCoach', () => () => ({ appBarTitle: '' }));

const RESOURCE_TITLE = 'Interactive resource';
const MISSING_TITLE = coreStrings.$tr('resourceNotFoundOnDevice');

function renderPage() {
  useUser.mockImplementation(() => useUserMock({ isCoach: true }));
  store.replaceState(makeStore().state);
  store.state.classSummary = {
    ...store.state.classSummary,
    id: 'class',
    name: 'Class 1',
    lessonMap: { lesson: { title: 'Lesson One', node_ids: ['node-1', 'node-missing'] } },
    learnerMap: { learner: { id: 'learner', name: 'Learner One' } },
    contentNodeMap: {
      'node-1': {
        node_id: 'node-1',
        content_id: 'content-1',
        title: RESOURCE_TITLE,
        kind: 'h5p',
        learning_activities: [LearningActivities.EXPLORE],
      },
    },
  };
  const router = new VueRouter({
    routes: [
      { path: '/lessons/:lessonId/learners/:learnerId', name: 'test' },
      { path: '/lessons/:lessonId', name: PageNames.LESSON_SUMMARY },
    ],
  });
  router.push({ name: 'test', params: { lessonId: 'lesson', learnerId: 'learner' } });
  return render(LessonLearnerPage, {
    store,
    routes: router,
  });
}

function iconsInRow(name) {
  const cell = screen.getByRole('cell', { name });
  return iconsIn(cell);
}

describe('LessonLearnerPage resource icons', () => {
  it("shows a resource's learning activity icon", () => {
    renderPage();
    expect(iconsInRow(RESOURCE_TITLE)).toEqual(['interactSolid']);
  });

  it('shows the warning icon for a resource missing from the device', () => {
    renderPage();
    expect(iconsInRow(MISSING_TITLE)).toEqual(['warning']);
  });
});
