import { fireEvent, render, screen, waitFor } from '@testing-library/vue';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line import-x/named
import { coreString } from 'kolibri/uiText/commonCoreStrings';
import { coachStrings } from '../../common/commonCoachStrings';
import makeStore from '../../../__tests__/utils/makeStore';
import LessonCreationPage from '../LessonCreationPage.vue';
import LessonsRootPage from '../LessonsRootPage.vue';

jest.mock('kolibri-common/composables/usePageLoading');
jest.mock('kolibri/composables/useUser');
jest.mock('../../../composables/fetchClassSyncStatus');
jest.mock('kolibri/urls');
jest.mock('kolibri/router', () => ({
  getRoute: jest.fn((name, params) => ({ name, params })),
  getReactiveRoute: jest.fn(() => ({ params: {} })),
}));

describe('Blank lesson title', () => {
  it.each([
    ['creation page', LessonCreationPage],
    ['lessons modal', LessonsRootPage],
  ])('shows the required field error on the %s', async (_, component) => {
    useUser.mockImplementation(() => useUserMock({ isCoach: true }));
    const store = makeStore();
    store.state.classSummary.id = 'class-a';
    store.state.classSummary.name = 'Class A';
    store.state.lessonsRoot.lessons = [];
    let rejectLesson;
    const pending = new Promise((resolve, reject) => {
      rejectLesson = reject;
    });
    jest
      .spyOn(store, 'dispatch')
      .mockImplementation(action =>
        action === 'lessonsRoot/createLesson' ? pending : Promise.resolve(),
      );
    render(component, {
      store,
      routes: [
        { path: '/test' },
        { path: '/lessons', name: 'LESSONS_ROOT' },
        { path: '/lessons/new', name: 'LESSON_CREATION_ROOT' },
      ],
      data: () => ({ showModal: true }),
    });
    const title = await screen.findByRole('textbox', { name: coachStrings.titleLabel$() });
    const action = component === LessonCreationPage ? 'saveChangesAction' : 'continueAction';
    const submit = screen.getByRole('button', { name: coreString(action) });
    submit.focus();
    await fireEvent.click(submit);
    await waitFor(() => expect(title).toBeDisabled());
    rejectLesson({
      response: { data: [{ id: 'BLANK', metadata: { field: 'title' } }] },
    });
    await waitFor(() => {
      expect(title.closest('fieldset')).toHaveTextContent(coreString('requiredFieldError'));
      expect(title).toHaveFocus();
    });
  });
});
