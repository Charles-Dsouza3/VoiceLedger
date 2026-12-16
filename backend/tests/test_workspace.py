from app.workspace import assistant, Request, complete
from app.orders import confirm_order, OrderError, patch_order, OrderPatch
from app.models import Product, Order, Task
from app.documents import read_document
import pytest

def test_flow(db):
    r=assistant(Request(transcript="ABC Traders needs 20 bags of basmati rice and 10 packets of sugar by Friday", document="Sugar qty 9"),db)
    assert [i["quantity"] for i in r["items"]]==[20,10]
    assert any(f["code"]=="MISMATCH" for f in r["flags"])
    product=db.query(Product).filter_by(sku="SUGAR-1").one()
    assert product.stock==800
    with pytest.raises(OrderError):
        confirm_order(db,r["order_id"])
    confirm_order(db,r["order_id"],True)
    assert product.stock==790
    with pytest.raises(OrderError):
        confirm_order(db,r["order_id"],True)
    assert product.stock==790

@pytest.mark.parametrize("text",["ABC Traders बीस पैकेट चीनी कल","ABC Traders bees packets sugar kal"])
def test_languages(db,text):
    r=assistant(Request(transcript=text),db)
    assert r["items"][0]["quantity"]==20

def test_lookup(db):
    r=assistant(Request(transcript="sugar stock"),db)
    assert r["products"][0]["stock"]==800
    assert not db.query(Order).count()

def test_pdf():
    import pymupdf
    with pymupdf.open() as doc:
        doc.new_page().insert_text((40,50),"Sugar qty 4")
        assert "Sugar qty 4" in read_document(doc.tobytes(),"order.pdf")
