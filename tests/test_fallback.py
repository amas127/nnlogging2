import typing as tp

import nnlogging2._fallback as fb


class TestFallback:
    class TestCls:
        attr: fb.Fallback = fb.Fallback(None)

    def test__init__(self):
        inst = fb.Fallback(None)
        assert inst.val is None

    def test__set_name__(self):
        assert self.TestCls.__dict__["attr"].name_public == "attr"
        assert self.TestCls.__dict__["attr"].name_private == "_attr"

    def test__get__(self):
        inst = self.TestCls()
        assert self.TestCls.attr is None
        assert inst.attr is None

    def test__set__(self):
        inst = self.TestCls()
        inst.attr = True
        assert inst.attr is True
        assert self.TestCls.attr is None

    def test__delete__(self):
        inst = self.TestCls()
        inst.attr = 1
        del inst.attr
        assert inst.attr is self.TestCls.attr


class TestFallbackProtectorMeta:
    def test__set_attr__(self):

        class ClsProtected(metaclass=fb.FallbackProtectorMeta):
            attr: tp.Any = fb.Fallback(None)

        class ClsNoProtection:
            attr: tp.Any = fb.Fallback(None)

        assert ClsProtected.attr is None
        assert ClsNoProtection.attr is None

        ClsProtected.attr = True
        ClsNoProtection.attr = True
        assert type(ClsProtected.__dict__["attr"]) is fb.Fallback
        assert type(ClsNoProtection.__dict__["attr"]) is bool
