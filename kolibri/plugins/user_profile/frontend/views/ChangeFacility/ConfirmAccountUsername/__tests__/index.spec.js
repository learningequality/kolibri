import { computed } from 'vue';
import { render, screen, fireEvent } from '@testing-library/vue';
import ConfirmAccountUsername from '../index.vue';

const sendMachineEvent = jest.fn();
function renderComponent({ targetFacility } = {}) {
  render(ConfirmAccountUsername, {
    provide: {
      changeFacilityService: {
        send: sendMachineEvent,
      },
      state: computed(() => ({ targetFacility })),
    },
  });
}

describe(`ChangeFacility/ConfirmAccountUsername`, () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it(`smoke test`, () => {
    render(ConfirmAccountUsername);
    expect(screen.getByRole('heading', { name: /confirm account username/i })).toBeInTheDocument();
  });

  it(`shows the 'Create new account' button`, () => {
    renderComponent();
    expect(screen.getByRole('button', { name: /create new account/i })).toBeInTheDocument();
  });

  describe(`when learners are not allowed to sign up in the target facility`, () => {
    it(`'Create new account' button is disabled`, () => {
      renderComponent({ targetFacility: { learner_can_sign_up: false } });
      expect(screen.getByRole('button', { name: /create new account/i })).toBeDisabled();
    });
  });

  describe(`when learners are allowed to sign up in the target facility`, () => {
    beforeEach(() => {
      renderComponent({ targetFacility: { learner_can_sign_up: true } });
    });

    it(`'Create new account' button is enabled`, () => {
      expect(screen.getByRole('button', { name: /create new account/i })).not.toBeDisabled();
    });

    it(`Clicking the 'Create new account' button sends the 'NEW' event to the state machine`, () => {
      fireEvent.click(screen.getByRole('button', { name: /create new account/i }));
      expect(sendMachineEvent).toHaveBeenCalledWith({
        type: 'NEW',
      });
    });
  });
});