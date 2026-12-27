import { render, screen } from '@testing-library/vue';
import '@testing-library/jest-dom';
import LearningActivities from 'kolibri-constants/labels/LearningActivities';
import { iconsIn } from '../../../../../__tests__/utils/stubKIcon';
import makeStore from '../../../../../__tests__/utils/makeStore';
import LessonResourcesTable from '../LessonResourcesTable.vue';

function renderTable(entries) {
  return render(LessonResourcesTable, {
    store: makeStore(),
    routes: [{ path: '/', name: 'test' }],
    props: { entries },
  });
}

function iconsInTitleCell(title) {
  const cell = screen.getByRole('cell', { name: title });
  return iconsIn(cell);
}

describe('LessonResourcesTable', () => {
  it("shows a resource's learning activity icon", () => {
    renderTable([
      {
        node_id: 'node-1',
        title: 'Interactive resource',
        kind: 'h5p',
        learning_activities: [LearningActivities.EXPLORE],
      },
    ]);

    expect(iconsInTitleCell('Interactive resource')).toEqual(['interactSolid']);
  });

  it('shows the "all activities" icon for a resource with several learning activities', () => {
    renderTable([
      {
        node_id: 'node-1',
        title: 'Mixed resource',
        kind: 'video',
        learning_activities: [LearningActivities.WATCH, LearningActivities.READ],
      },
    ]);

    expect(iconsInTitleCell('Mixed resource')).toEqual(['allActivities']);
  });

  it('shows the warning icon for a resource missing from the device', () => {
    renderTable([{ node_id: 'node-1', title: 'Missing resource', missing: true }]);

    expect(iconsInTitleCell('Missing resource')).toEqual(['warning']);
  });
});
