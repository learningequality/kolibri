import { computed } from 'vue';
import { render, screen, fireEvent } from '@testing-library/vue';
import { FacilityUserGender } from 'kolibri/constants';
import ConfirmAccountDetails from '../ConfirmAccountDetails';

const sendMachineEvent = jest.fn();

function renderComponent({ targetFacility, targetAccount, username } = {}) {
  render(ConfirmAccountDetails, {
    provide: {
      changeFacilityService: {
        send: sendMachineEvent,
      },
      state: computed(() => ({
        targetFacility,
        targetAccount,
        username,
      })),
    },
  });
}

describe(`ChangeFacility/MergeAccountDialog/ConfirmAccountDetails`, () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it(`smoke test`, () => {
    renderComponent();
    expect(screen.getByRole('heading', { name: /confirm/i })).toBeInTheDocument();
  });

  it(`Show correct info`, () => {
    renderComponent({
      targetFacility: { name: 'Test Facility' },
      targetAccount: {
        full_name: 'Test Full Name',
        username: 'remote_username',
        gender: FacilityUserGender.FEMALE,
        id_number: 'test id',
        birth_year: '1989',
      },
      username: 'TestLocalUser',
    });
    expect(
      screen.getByText(/Your account will be merged into this account in 'Test Facility'/),
    ).toBeInTheDocument();
    expect(screen.getByTestId('fullname').textContent).toEqual('Test Full Name');
    expect(screen.getByTestId('username').textContent).toEqual('remote_username');
    expect(screen.getByTestId('gender').textContent).toEqual('Female');
    expect(screen.getByTestId('idnumber').textContent).toEqual('test id');
    expect(screen.getByTestId('birthyear').textContent).toEqual('1989');
  });

  it(`clicking the continue button sends the continue event to the state machine`, () => {
    renderComponent();
    fireEvent.click(screen.getByTestId('continueButton'));
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'CONTINUE',
    });
  });

  it(`clicking the back button sends the back event to the state machine`, () => {
    renderComponent();
    fireEvent.click(screen.getByTestId('backButton'));
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'BACK',
    });
  });
});