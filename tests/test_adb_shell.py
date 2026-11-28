import shlex

from toolscripts.adb.shell import input_text_arg, shell_quote


def _device_sh_words(command_tail: str) -> list[str]:
    # adb joins its args with spaces and the device's sh re-splits them.
    return shlex.split(command_tail)


def test_shell_quote_keeps_query_string_intact():
    url = "myapp://open?a=1&b=2;rm -rf x"
    assert _device_sh_words(f"am start -d {shell_quote(url)}") == ["am", "start", "-d", url]


def test_shell_quote_handles_single_quotes():
    url = "myapp://say?msg=it's"
    assert _device_sh_words(shell_quote(url)) == [url]


def test_input_text_arg_encodes_spaces_as_percent_s():
    assert _device_sh_words(f"input text {input_text_arg('a b')}") == ["input", "text", "a%sb"]


def test_input_text_arg_quotes_metacharacters():
    text = "x&y 'z' $HOME"
    assert _device_sh_words(input_text_arg(text)) == ["x&y%s'z'%s$HOME"]
