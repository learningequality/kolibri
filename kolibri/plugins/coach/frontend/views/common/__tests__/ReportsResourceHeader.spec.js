import VueRouter from 'vue-router';
import { render, screen } from '@testing-library/vue';
import '@testing-library/jest-dom';
import LearningActivities from 'kolibri-constants/labels/LearningActivities';
import { iconsIn } from '../../../__tests__/utils/stubKIcon';
import makeStore from '../../../__tests__/utils/makeStore';
import { PageNames } from '../../../constants';
import ReportsResourceHeader from '../ReportsResourceHeader';

jest.mock('kolibri/router', () => ({
  getRoute: jest.fn((name, params) => ({ name, params })),
}));

async function renderHeader(resource) {
  const store = makeStore();
  store.commit('classSummary/CREATE_ITEM', {
    map: 'lessonMap',
    id: 'lesson-1',
    object: { id: 'lesson-1', title: 'Lesson 1' },
  });
  const router = new VueRouter({
    routes: [
      { path: '/:classId/lessons/:lessonId/resource', name: 'test' },
      { path: '/:classId/lessons/:lessonId', name: PageNames.LESSON_SUMMARY },
    ],
  });
  await router.push('/class-1/lessons/lesson-1/resource');
  return render(ReportsResourceHeader, { store, routes: router, props: { resource } });
}

describe('ReportsResourceHeader', () => {
  it("shows the resource's learning activity icon in its heading", async () => {
    await renderHeader({
      title: 'Interactive resource',
      kind: 'h5p',
      learning_activities: [LearningActivities.EXPLORE],
      available: true,
    });

    expect(iconsIn(screen.getByRole('heading', { level: 1 }))).toEqual(['interactSolid']);
  });
});
