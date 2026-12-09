import { watch } from 'vue';

export default function useNotificationRefresh(store, isRelevant, refetch) {
  const initial = store.getters['coachNotifications/maxNotificationTimestamp'];
  let baselineMs = initial ? new Date(initial).getTime() : 0;
  let lastClassroomId = store.state.coachNotifications?.notificationsClassroomId;

  watch(
    [
      () => store.state.coachNotifications?.notificationsClassroomId,
      () => store.getters['coachNotifications/maxNotificationTimestamp'],
    ],
    ([classroomId, newTimestamp]) => {
      if (classroomId !== lastClassroomId) {
        lastClassroomId = classroomId;
        baselineMs = newTimestamp ? new Date(newTimestamp).getTime() : 0;
        return;
      }

      if (!newTimestamp) return;
      const newMs = new Date(newTimestamp).getTime();
      if (newMs <= baselineMs) return;

      const notifications = store.state.coachNotifications?.notifications || [];
      const hasRelevant = notifications.some(
        n => new Date(n.timestamp).getTime() > baselineMs && isRelevant(n),
      );
      baselineMs = newMs;
      if (hasRelevant) {
        refetch();
      }
    },
  );
}
