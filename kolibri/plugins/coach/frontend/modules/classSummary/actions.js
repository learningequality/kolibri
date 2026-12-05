import { NotificationEvents, NotificationObjects } from '../../constants/notificationsConstants';

const { QUIZ, LESSON, RESOURCE } = NotificationObjects;

// Updates examLearnerStatusMap and contentLearnerStatusMap
// when new notifications appear in coachNotifications module.
export function updateWithNotifications(store, notifications) {
  const examLearnerStatusMapUpdates = [];
  const contentLearnerStatusMapUpdates = [];
  const { learnerMap, examMap, contentNodeMap, lessonMap } = store.state;

  if (!notifications || !notifications.length) {
    return;
  }
  const sortedNotifications = notifications.sort((n1, n2) => {
    return new Date(n1.timestamp) - new Date(n2.timestamp);
  });

  for (const nIdx in sortedNotifications) {
    const notification = sortedNotifications[nIdx];
    const { object } = notification;

    // Short-circuit the update if there are missing learners, exams, lessons,
    // or content nodes in classSummary.
    if (!learnerMap[notification.user_id]) {
      return store.dispatch('loadClassSummary', store.state.id);
    }

    // Course notifications carry synthetic quiz ids and raw ContentNode ids, which are
    // never in these maps. Course pages get their progress from useCourseSession instead.
    if (notification.course_session_id) continue;

    let reloadSummary = false;

    if (object === QUIZ) {
      reloadSummary = reloadSummary || !examMap[notification.quiz_id];
    }
    if (object === LESSON || object === RESOURCE) {
      reloadSummary = reloadSummary || !lessonMap[notification.lesson_id];
    }
    if (object === RESOURCE) {
      reloadSummary = reloadSummary || !contentNodeMap[notification.contentnode_id];
    }

    if (reloadSummary) return store.dispatch('loadClassSummary', store.state.id);

    const update = {
      learner_id: notification.user_id,
      status: notification.event,
      last_activity: new Date(notification.timestamp),
    };

    if (object === RESOURCE) {
      contentLearnerStatusMapUpdates.push({
        ...update,
        content_id: contentNodeMap[notification.contentnode_id].content_id,
      });
    }

    if (object === QUIZ) {
      // May not be necessary to add the status in the backend.
      // If so - then remove this.
      if (update.status === 'Answered') {
        update.status = 'Started';
      }
      examLearnerStatusMapUpdates.push({
        ...update,
        num_correct: notification.quiz_num_correct,
        num_answered: notification.quiz_num_answered,
        exam_id: notification.quiz_id,
        ...(update.status === NotificationEvents.COMPLETED && { submitted: true }),
      });
    }
  }

  // The mutation replaces both status maps wholesale, so an empty commit still
  // invalidates every getter derived from them.
  if (!examLearnerStatusMapUpdates.length && !contentLearnerStatusMapUpdates.length) {
    return;
  }

  store.commit('APPLY_NOTIFICATION_UPDATES', {
    examLearnerStatusMapUpdates,
    contentLearnerStatusMapUpdates,
  });
}
