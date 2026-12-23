import { render, screen } from '@testing-library/vue';
import { LearningActivities } from 'kolibri/constants';
import { iconsIn } from '../../../../__tests__/utils/stubKIcon';
import NotificationCard from '../NotificationCard';
import { cardTextForNotification, nStrings } from '../notificationStrings';
import { PageNames } from '../../../../constants';
import { CollectionTypes } from '../../../../constants/lessonsConstants';
import {
  NotificationEvents,
  NotificationObjects,
} from '../../../../constants/notificationsConstants';

const notification = {
  event: NotificationEvents.COMPLETED,
  object: NotificationObjects.LESSON,
  resource: {
    type: 'lesson',
    learning_activities: [],
  },
  assignment: {
    name: 'Lesson 1',
    type: 'Lesson',
  },
  collection: {
    name: 'Group 1',
    type: CollectionTypes.LEARNERGROUP,
    id: 'Test_id',
  },
  learnerSummary: {
    firstUserId: 'learner_test',
    firstUserName: 'JB',
    total: 1,
  },
  timestamp: '2019-01-17 01:29:04.016364',
};

const GROUP = { name: 'Group 1', type: CollectionTypes.LEARNERGROUP };
const ASSIGNMENT = { name: 'Lesson 1', type: 'Lesson' };
const THREE_DAYS_MS = 3 * 24 * 60 * 60 * 1000;
const ELAPSED_TIME = '3 days ago';
const routes = Object.values(PageNames).map(name => ({ name, path: `/${name}` }));

function renderComponent({ notification: notificationOverrides = {}, props = {} } = {}) {
  return render(NotificationCard, {
    routes,
    props: {
      notification: {
        assignment: {},
        resource: { learning_activities: [] },
        learnerSummary: {},
        collection: {},
        ...notificationOverrides,
      },
      ...props,
    },
  });
}

describe('NotificationCard', () => {
  it('shows a link describing what happened', () => {
    renderComponent({ notification });
    const name = nStrings.$tr('individualCompleted', { learnerName: 'JB', itemName: 'Lesson 1' });
    const link = screen.getByRole('link', { name });
    expect(link).toHaveAttribute('href', expect.stringContaining(PageNames.LEARNER_LESSON_REPORT));
  });

  describe('elapsed time', () => {
    beforeEach(() => {
      jest.useFakeTimers();
      jest.setSystemTime(new Date(notification.timestamp).getTime() + THREE_DAYS_MS);
    });

    afterEach(() => {
      jest.useRealTimers();
    });

    it('shows the elapsed time when showTime is true', () => {
      renderComponent({ notification, props: { showTime: true } });
      expect(screen.getByText(ELAPSED_TIME)).toBeInTheDocument();
    });

    it('hides the elapsed time when showTime is false', () => {
      renderComponent({ notification, props: { showTime: false } });
      expect(screen.queryByText(ELAPSED_TIME)).not.toBeInTheDocument();
    });
  });

  it.each([
    ['only a group', GROUP, {}, GROUP.name],
    ['a group and an assignment', GROUP, ASSIGNMENT, `${GROUP.name} • ${ASSIGNMENT.name}`],
    ['only an assignment', {}, ASSIGNMENT, ASSIGNMENT.name],
  ])('shows the correct context line with %s', (_, collection, assignment, expected) => {
    renderComponent({ notification: { ...notification, collection, assignment } });
    expect(screen.getByText(expected, { selector: 'p' })).toBeInTheDocument();
  });

  it('shows no context line with neither group nor assignment', () => {
    renderComponent({ notification: { ...notification, collection: {}, assignment: {} } });
    expect(screen.getByTestId('context')).toHaveTextContent('');
  });

  describe('content icon', () => {
    const courseNotification = {
      ...notification,
      course_session_id: 'course_session_1',
      classroom_id: 'classroom_1',
    };

    function resourceNotification(resource) {
      return {
        ...courseNotification,
        object: NotificationObjects.RESOURCE,
        resource: { name: 'Resource 1', ...resource },
      };
    }

    function iconsBesideLink(cardNotification) {
      renderComponent({ notification: cardNotification });
      const link = screen.getByRole('link', { name: cardTextForNotification(cardNotification) });
      return iconsIn(link.parentElement);
    }

    it.each([
      ['one learning activity', [LearningActivities.EXPLORE], 'interactSolid'],
      [
        'several learning activities',
        [LearningActivities.WATCH, LearningActivities.READ],
        'allActivities',
      ],
    ])("shows a resource's icon for %s", (_, learningActivities, icon) => {
      const icons = iconsBesideLink(
        resourceNotification({ type: 'h5p', learning_activities: learningActivities }),
      );
      expect(icons).toEqual([icon]);
    });

    it('shows no icon for a resource with no learning activities', () => {
      const icons = iconsBesideLink(
        resourceNotification({ type: 'video', learning_activities: [] }),
      );
      expect(icons).toEqual([]);
    });

    it('shows the warning icon for a resource not found on the device', () => {
      const icons = iconsBesideLink(resourceNotification({ type: '', learning_activities: [] }));
      expect(icons).toEqual(['warning']);
    });

    it.each([
      ['lesson', NotificationObjects.LESSON, 'lesson'],
      ['quiz', NotificationObjects.QUIZ, 'quiz'],
    ])('shows the %s icon for a %s notification', (_, object, icon) => {
      const icons = iconsBesideLink({
        ...courseNotification,
        object,
        resource: { name: '', type: 'video', learning_activities: [LearningActivities.WATCH] },
      });
      expect(icons).toEqual([icon]);
    });
  });
});
