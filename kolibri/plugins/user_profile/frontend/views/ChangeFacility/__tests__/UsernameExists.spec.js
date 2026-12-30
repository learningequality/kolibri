import { render, screen, fireEvent } from '@testing-library/vue';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { createTranslator } from 'kolibri/utils/i18n';
import { profileStrings } from '../../commonProfileStrings';
import UsernameExists from '../UsernameExists';

const { changeFacilityInfoLine1$, changeFacilityInfoLine2$ } = createTranslator(
  UsernameExists.name,
  UsernameExists.$trs,
);

const USERNAME = 'test1';
const FACILITY_NAME = 'Test Facility';

const sendMachineEvent = jest.fn();

function renderComponent({ targetFacility = { name: FACILITY_NAME }, username = USERNAME } = {}) {
  return render(UsernameExists, {
    provide: {
      changeFacilityService: {
        send: sendMachineEvent,
      },
      state: {
        value: {
          targetFacility,
          username,
        },
      },
    },
  });
}

const getMergeButton = () => screen.getByRole('button', { name: profileStrings.mergeAccounts$() });
const getCreateButton = () => screen.getByRole('button', { name: profileStrings.createAccount$() });

describe('ChangeFacility/UsernameExists', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('smoke test', () => {
    renderComponent();
    expect(
      screen.getByRole('heading', { name: coreStrings.changeLearningFacility$() }),
    ).toBeInTheDocument();
  });

  it('explains that the username already exists in the target facility', () => {
    renderComponent();
    expect(screen.getByTestId('line1')).toHaveTextContent(
      changeFacilityInfoLine1$({ username: USERNAME, target_facility: FACILITY_NAME }),
    );
    expect(screen.getByTestId('line2')).toHaveTextContent(
      changeFacilityInfoLine2$({ target_facility: FACILITY_NAME }),
    );
  });

  it('goes to merging the accounts when the merge button is clicked', async () => {
    renderComponent();
    await fireEvent.click(getMergeButton());
    expect(sendMachineEvent).toHaveBeenCalledWith({ type: 'MERGE' });
  });

  it('goes to creating a new account when the create button is clicked', async () => {
    renderComponent();
    expect(getCreateButton()).toBeEnabled();
    await fireEvent.click(getCreateButton());
    expect(sendMachineEvent).toHaveBeenCalledWith({ type: 'NEW' });
  });

  it('does not allow creating a new account when the facility does not allow learner sign-up', () => {
    renderComponent({ targetFacility: { name: FACILITY_NAME, learner_can_sign_up: false } });
    expect(getCreateButton()).toBeDisabled();
  });
});
