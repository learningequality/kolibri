from random import randint

# The lowest integer that can be encoded
# in a Django IntegerField across all backends
MIN_INTEGER = -2147483648


def random_mastery_level():
    # To prevent coach assigned quiz mastery logs from propagating to older
    # Kolibri versions, we use negative mastery levels for these.
    # Also, to prevent collisions between mastery logs for practice quizzes
    # and mastery logs for exercises with the same content_id we also
    # use negative mastery levels for practice quizzes.
    # In older versions of Kolibri the mastery_level is validated to be
    # between 1 and 10 - so these values will fail validation and hence will
    # not be deserialized from the morango store.
    # We choose a random integer across the range of acceptable values,
    # in order to prevent collisions across multiple devices when users
    # start different tries of the same coach assigned quiz.
    # With a length of 9 digits for the decimal number, we would need approximately
    # 45 tries to have a 1 in a million chance of a collision.
    # Numbers derived using the formula for the generalized birthday problem:
    # https://en.wikipedia.org/wiki/Birthday_problem#The_generalized_birthday_problem
    # n=sqrt(2*d*ln(1/(1-p))
    # where d is the number of combinations of d digits, p is the probability
    # So for 9 digits, d = 10^9
    # p = 0.000001 for one in a million
    return randint(MIN_INTEGER, -1)
