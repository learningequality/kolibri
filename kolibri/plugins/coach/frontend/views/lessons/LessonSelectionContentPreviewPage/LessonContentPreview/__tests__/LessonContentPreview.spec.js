import { render, screen } from '@testing-library/vue';
import '@testing-library/jest-dom';
import LearningActivities from 'kolibri-constants/labels/LearningActivities';
import { iconsIn } from '../../../../../__tests__/utils/stubKIcon';
import makeStore from '../../../../../__tests__/utils/makeStore';
import LessonContentPreview from '../index.vue';

describe('LessonContentPreview', () => {
  it("shows the resource's learning activity icon in its heading", () => {
    render(LessonContentPreview, {
      store: makeStore(),
      routes: [{ path: '/', name: 'test' }],
      props: {
        currentContentNode: {
          title: 'Interactive resource',
          kind: 'h5p',
          learning_activities: [LearningActivities.EXPLORE],
        },
        isSelected: false,
        completionData: null,
      },
    });

    expect(iconsIn(screen.getByRole('heading', { level: 1 }))).toEqual(['interactSolid']);
  });
});
