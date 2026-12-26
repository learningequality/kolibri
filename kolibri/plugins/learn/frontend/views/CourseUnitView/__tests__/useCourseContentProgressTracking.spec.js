import { ref } from 'vue';
import { render } from '@testing-library/vue';
import flushPromises from 'flush-promises';
import { error } from 'kolibri/utils/appError';
import TrackProgressResource from 'kolibri-common/apiResources/TrackProgressResource';
import pending from '../../../__tests__/utils/pending';
import useCourseContentProgress from '../useCourseContentProgressTracking';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri-common/apiResources/TrackProgressResource');

describe('useCourseContentProgress', () => {
  it('ignores a session failure after the page is left', async () => {
    const session = pending();
    TrackProgressResource.create.mockReturnValue(session.promise);
    const { unmount } = render({
      setup() {
        useCourseContentProgress({
          contentNode: ref(null),
          courseSessionId: ref('course'),
          activeTest: ref({ unitId: 'unit', testType: 'pre' }),
        });
      },
      render: h => h('div'),
    });
    await flushPromises();
    expect(TrackProgressResource.create).toHaveBeenCalledTimes(1);
    unmount();
    session.reject({ response: { status: 500 } });
    await flushPromises();
    expect(error.value).toBeNull();
  });
});
