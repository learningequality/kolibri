import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import { PageNames } from '../constants';
import AttendanceNewPage from '../views/attendance/AttendanceNewPage';
import AttendanceHistoryPage from '../views/attendance/AttendanceHistoryPage';
import AttendanceEditPage from '../views/attendance/AttendanceEditPage';
import { RouteSegments, COMPACT_UUID_PATTERN } from './utils';

const { CLASS } = RouteSegments;

function defaultHandler() {
  pageLoading.value = false;
}

export default [
  {
    name: PageNames.ATTENDANCE_NEW,
    path: CLASS + '/attendance/new',
    component: AttendanceNewPage,
    handler: defaultHandler,
  },
  {
    name: PageNames.ATTENDANCE_HISTORY,
    path: CLASS + '/attendance/history',
    component: AttendanceHistoryPage,
    handler: defaultHandler,
  },
  {
    name: PageNames.ATTENDANCE_EDIT,
    path: CLASS + `/attendance/:attendanceId(${COMPACT_UUID_PATTERN})`,
    component: AttendanceEditPage,
    handler: defaultHandler,
  },
];
