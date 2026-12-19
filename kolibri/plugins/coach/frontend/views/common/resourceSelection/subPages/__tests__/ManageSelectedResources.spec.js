import { render } from '@testing-library/vue';
import '@testing-library/jest-dom';
import LearningActivities from 'kolibri-constants/labels/LearningActivities';
import '../../../../../__tests__/utils/stubKIcon';
import ManageSelectedResources from '../ManageSelectedResources.vue';
import { SelectionTarget } from '../../contants.js';

const routes = [{ path: '/test', name: 'test' }];

function renderPage(selectedResourceOverrides = {}) {
  return render(ManageSelectedResources, {
    props: {
      selectedResources: [
        {
          id: 'resource-1',
          title: 'A resource',
          files: [],
          learning_activities: [],
          ...selectedResourceOverrides,
        },
      ],
      target: SelectionTarget.LESSON,
      getResourceLink: () => ({ name: 'test' }),
    },
    routes,
  });
}

describe('ManageSelectedResources', () => {
  it('shows the "all activities" icon for a resource with more than one learning activity', () => {
    const { container } = renderPage({
      learning_activities: [LearningActivities.WATCH, LearningActivities.EXPLORE],
    });

    expect(container.querySelector('.icon-style').dataset.icon).toEqual('allActivities');
  });

  it('shows the single activity icon for a resource with one learning activity', () => {
    const { container } = renderPage({ learning_activities: [LearningActivities.WATCH] });

    expect(container.querySelector('.icon-style').dataset.icon).toEqual('watchSolid');
  });
});
