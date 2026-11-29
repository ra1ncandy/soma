package invoice;

/** The Java counterpart of the ValueError the Python code raises for bad input. */
final class InputError extends Exception {
    InputError(String message) {
        super(message);
    }
}
