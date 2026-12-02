package com.tradingindicator.alerts;

import org.json.JSONObject;
import java.text.DateFormat;
import java.util.Date;

final class CardText {
    static String number(JSONObject object,String key){Object value=object==null?null:object.opt(key);if(!(value instanceof Number)||!Double.isFinite(((Number)value).doubleValue()))return "Unavailable";return new java.text.DecimalFormat("0.##########").format(((Number)value).doubleValue());}
    static boolean signal(JSONObject event){
        JSONObject details=event.optJSONObject("details");
        String side=details==null?"":details.optString("side","");
        String field=event.optString("field","");
        return side.equals("BUY")||side.equals("SELL")||field.equals("decision.buy")||field.equals("decision.sell")||
            field.isEmpty()&&(event.optString("name").equals("BUY")||event.optString("name").equals("SELL"));
    }
    static String title(JSONObject event){
        JSONObject details=event.optJSONObject("details");
        String side=details==null?"":details.optString("side","");
        String name=side.equals("BUY")||side.equals("SELL")?side:event.optString("name");
        return event.optString("symbol")+" "+event.optString("interval")+" "+name;
    }
    static String body(JSONObject event){
        if(!signal(event))return event.optString("message",event.optString("symbol")+" "+event.optString("interval")+": "+event.optString("name")+".");
        JSONObject d=event.optJSONObject("details");JSONObject upper=d==null?null:d.optJSONObject("upper"),lower=d==null?null:d.optJSONObject("lower");
        return "Price "+number(d,"price")+" · Confidence "+number(d,"confidence")+"/100\nSell zone upper "+number(upper,"high")+"\nBuy zone lower "+number(lower,"low");
    }
    static String time(JSONObject event){return DateFormat.getDateTimeInstance(DateFormat.MEDIUM,DateFormat.SHORT).format(new Date(event.optLong("created")));}
}
