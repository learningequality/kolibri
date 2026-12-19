import { watch } from 'vue';

function toTimestampMs(timestamp) {
  return timestamp ? new Date(timestamp).getTime() : 0;
}

/**
 * Watches coach notifications and calls `refetch` when any notification newer
 * than the current baseline satisfies `isRelevant(notification)`.
 * Resets the baseline without refetching when the notification list switches
 * to a different classroom.
 * @param {object} store - Vuex store instance
 * @param {Function} isRelevant - Predicate function `(notification) => boolean`
 * @param {Function} refetch - Callback invoked when a relevant notification arrives
 */
export default function useNotificationRefresh(store, isRelevant, refetch) {
  let lastClassroomId = store.state.coachNotifications.notificationsClassroomId;
  let baselineMs = toTimestampMs(store.getters['coachNotifications/maxNotificationTimestamp']);

  watch(
    () => [
      store.state.coachNotifications.notificationsClassroomId,
      store.getters['coachNotifications/maxNotificationTimestamp'],
    ],
    ([classroomId, newTimestamp]) => {
      const newMs = toTimestampMs(newTimestamp);

      if (classroomId !== lastClassroomId) {
        lastClassroomId = classroomId;
        baselineMs = newMs;
        return;
      }

      if (!newTimestamp || newMs <= baselineMs) return;

      const notifications = store.state.coachNotifications.notifications;
      const hasRelevant = notifications.some(
        n => toTimestampMs(n.timestamp) > baselineMs && isRelevant(n),
      );
      baselineMs = newMs;
      if (hasRelevant) {
        refetch();
      }
    },
  );
}
