import { computed } from 'vue';
import { render, screen, fireEvent, waitFor } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line
import CreateAccount from '../index.vue';

jest.mock('kolibri/composables/useUser');

const sendMachineEvent = jest.fn();

function renderComponent({ targetFacility } = {}) {
  render(CreateAccount, {
    provide: {
      changeFacilityService: {
        send: sendMachineEvent,
      },
      state: computed(() => ({
        targetFacility,
      })),
    },
  });
}

describe(`ChangeFacility/CreateAccount`, () => {
  beforeEach(() => {
    jest.clearAllMocks();
    useUser.mockImplementation(() => useUserMock());
  });

  it(`smoke test`, () => {
    renderComponent();
    expect(screen.getByRole('heading', { name: /new account/i })).toBeInTheDocument();
  });

  it(`shows the message about creating a new account in the target facility
    that contains user's full name and the target facility name`, () => {
    useUser.mockImplementation(() => useUserMock({ session: { full_name: 'Test User' } }));
    renderComponent({ targetFacility: { name: 'Test Facility' } });
    expect(
      screen.getByText(/New account for 'Test User' in 'Test Facility' learning facility/),
    ).toBeInTheDocument();
  });

  it(`shows the back button`, () => {
    renderComponent();
    expect(screen.getByRole('button', { name: /back/i })).toBeInTheDocument();
  });

  it(`shows the continue button`, () => {
    renderComponent();
    expect(screen.getByRole('button', { name: /continue/i })).toBeInTheDocument();
  });

  it(`shows the username textbox`, () => {
    renderComponent();
    const usernameInput = screen.getByRole('textbox', { name: /username/i });
    expect(usernameInput).toBeInTheDocument();
  });

  it(`shows the privacy modal link`, () => {
    renderComponent();
    expect(screen.getByText('Usage and privacy')).toBeInTheDocument();
  });

  describe(`when the target facility doesn't require password on learner accounts`, () => {
    it(`doesn't show the password textbox`, () => {
      renderComponent({ targetFacility: { learner_can_login_with_no_password: true } });
      expect(screen.queryByLabelText(/password/i)).not.toBeInTheDocument();
    });
  });

  describe(`when the target facility requires password on learner accounts`, () => {
    it(`shows the password textbox`, () => {
      renderComponent({ targetFacility: { learner_can_login_with_no_password: false } });
      expect(screen.getByLabelText(/password/i, { selector: 'input[type="password"]' })).toBeInTheDocument();
    });
  });

  it(`shows the message for users to remember their account information`, () => {
    renderComponent();
    expect(
      screen.getByText(/Important: please remember this account information. Write it down if needed./),
    ).toBeInTheDocument();
  });

  it(`clicking the back button sends the back event to the state machine`, () => {
    renderComponent();
    fireEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'BACK',
    });
  });

  describe(`when the new user account form is valid`, () => {
    it(`clicking the continue button sends the continue event with the form data as its value to the state machine`, async () => {
      renderComponent();

      // Set username
      const usernameInput = screen.getByRole('textbox', { name: /username/i });
      await userEvent.type(usernameInput, 'testusername');

      // Clear and type password for each password input
      const passwordInputs = screen.getAllByLabelText(/password/i).filter(el => el.tagName === 'INPUT');
      if (passwordInputs.length >= 2) {
        await userEvent.type(passwordInputs[0], 'testpassword');
        await userEvent.type(passwordInputs[1], 'testpassword');
      }

      // Click continue
      await userEvent.click(screen.getByRole('button', { name: /continue/i }));

      expect(sendMachineEvent).toHaveBeenCalledWith({
        type: 'CONTINUE',
        value: {
          username: 'testusername',
          password: 'testpassword',
        },
      });
    });
  });

  describe(`when the new user account form is invalid`, () => {
    it(`clicking the continue button doesn't send the continue event to the state machine`, () => {
      renderComponent();
      fireEvent.click(screen.getByRole('button', { name: /continue/i }));
      expect(sendMachineEvent).not.toHaveBeenCalled();
    });
  });
});