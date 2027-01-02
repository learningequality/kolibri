import { computed } from 'vue';
import { render, screen, within, fireEvent } from '@testing-library/vue';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { createTranslator } from 'kolibri/utils/i18n';
import ChooseAdmin, { pageTitleStrings } from '../index.vue';

const { description$ } = createTranslator(ChooseAdmin.name, ChooseAdmin.$trs);

const CURRENT_USER_ID = 'current-id';
const CURRENT_USER_NAME = 'Current User';
const LEARNER_1_NAME = 'Learner 1';
const LEARNER_2_ID = 'learner-2';
const LEARNER_2_NAME = 'Learner 2';
const FACILITY_USERS = [
  { id: CURRENT_USER_ID, full_name: CURRENT_USER_NAME, username: 'currentuser' },
  { id: 'learner-1', full_name: LEARNER_1_NAME, username: 'learner1' },
  { id: LEARNER_2_ID, full_name: LEARNER_2_NAME, username: 'learner2' },
];

const sendMachineEvent = jest.fn();

function renderComponent({ userId = CURRENT_USER_ID, sourceFacilityUsers = FACILITY_USERS } = {}) {
  return render(ChooseAdmin, {
    provide: {
      changeFacilityService: {
        send: sendMachineEvent,
      },
      state: computed(() => ({
        userId,
        sourceFacilityUsers,
      })),
    },
  });
}

const getContinueButton = () => screen.getByRole('button', { name: coreStrings.continueAction$() });

describe('ChangeFacility/ChooseAdmin', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('smoke test', () => {
    renderComponent();
    expect(
      screen.getByRole('heading', { name: pageTitleStrings.documentTitle$() }),
    ).toBeInTheDocument();
  });

  it('explains what the new super admin will do', () => {
    renderComponent();
    expect(screen.getByTestId('description')).toHaveTextContent(description$());
  });

  it('lets the user pick any other user of the facility', () => {
    renderComponent();
    const userTable = screen.getByTestId('userTable');
    const radios = within(userTable).getAllByRole('radio');
    expect(radios).toHaveLength(2);
    expect(within(userTable).getByRole('radio', { name: LEARNER_1_NAME })).toBeEnabled();
    expect(within(userTable).getByRole('radio', { name: LEARNER_2_NAME })).toBeEnabled();
  });

  it('does not let the user pick themselves', () => {
    renderComponent();
    expect(screen.queryByRole('radio', { name: CURRENT_USER_NAME })).not.toBeInTheDocument();
  });

  it('goes back when the back button is clicked', async () => {
    renderComponent();
    await fireEvent.click(screen.getByRole('button', { name: coreStrings.backAction$() }));
    expect(sendMachineEvent).toHaveBeenCalledWith({ type: 'BACK' });
  });

  describe('before a new super admin is chosen', () => {
    it('cannot continue', () => {
      renderComponent();
      expect(getContinueButton()).toBeDisabled();
    });
  });

  describe('after a new super admin is chosen', () => {
    beforeEach(async () => {
      renderComponent();
      await fireEvent.click(screen.getByRole('radio', { name: LEARNER_2_NAME }));
    });

    it('can continue', () => {
      expect(getContinueButton()).toBeEnabled();
    });

    it('sends the chosen user and continues when the continue button is clicked', async () => {
      await fireEvent.click(getContinueButton());
      expect(sendMachineEvent).toHaveBeenNthCalledWith(1, {
        type: 'SELECTNEWSUPERADMIN',
        value: LEARNER_2_ID,
      });
      expect(sendMachineEvent).toHaveBeenNthCalledWith(2, { type: 'CONTINUE' });
    });
  });
});
