import { render, screen } from '@testing-library/vue';
import '@testing-library/jest-dom';
import LearningActivities from 'kolibri-constants/labels/LearningActivities';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line import-x/named
import { iconsIn } from '../../../../__tests__/utils/stubKIcon';
import store from '../../../../store';
import { PageNames } from '../../../../constants';
import QuestionLearnersPage from '../QuestionLearnersPage.vue';

jest.mock('kolibri/composables/useUser');
jest.mock('kolibri-common/composables/usePageLoading');
jest.mock('kolibri/router', () => ({
  getRoute: jest.fn((name, params) => ({ name, params })),
  getReactiveRoute: jest.fn(() => ({ params: {} })),
}));
jest.mock('kolibri/components/pages/NotificationsRoot/internal/PingbackNotificationResource');
jest.mock(
  'kolibri/components/pages/NotificationsRoot/internal/PingbackNotificationDismissedResource',
);

const exercise = {
  title: 'Interactive exercise',
  kind: 'h5p',
  learning_activities: [LearningActivities.EXPLORE],
};

function renderPage(questionDetail) {
  useUser.mockImplementation(() => useUserMock({ isCoach: true }));
  store.commit('questionDetail/RESET_STATE');
  store.commit('questionDetail/SET_STATE', { title: 'Question 1', ...questionDetail });
  return render(QuestionLearnersPage, {
    store,
    routes: [
      { path: '/', name: 'test' },
      { path: '/quiz', name: PageNames.EXAM_SUMMARY },
    ],
  });
}

function headingIcons() {
  const heading = screen.getByRole('heading', { level: 1 });
  return iconsIn(heading);
}

describe('QuestionLearnersPage', () => {
  it("shows a lesson resource's learning activity icon in its heading", () => {
    renderPage({ exercise });

    expect(headingIcons()).toEqual(['interactSolid']);
  });

  it('shows the quiz icon in the heading of a quiz question', () => {
    renderPage({ exercise, exam: { id: 'quiz-1' } });

    expect(headingIcons()).toEqual(['quiz']);
  });
});
