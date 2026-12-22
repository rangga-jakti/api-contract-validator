from fastapi import FastAPI

app = FastAPI()

@app.delete("/orders/{order_id}")
def cancel_order(order_id: int):
    return {"message": "Order cancelled", "order_id": order_id}
