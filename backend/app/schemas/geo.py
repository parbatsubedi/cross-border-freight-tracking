"""GeoJSON-compatible geometry schemas and WKB <-> Pydantic converters (WGS84 / EPSG:4326).

Coordinate order follows GeoJSON (RFC 7946): ``[longitude, latitude]``.
"""

from typing import Annotated, Any, Literal

from geoalchemy2.elements import WKBElement, WKTElement
from geoalchemy2.shape import from_shape, to_shape
from pydantic import BaseModel, BeforeValidator, Field, field_validator
from shapely.geometry import LineString, Point, Polygon, mapping

SRID = 4326

Longitude = Annotated[float, Field(ge=-180, le=180)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Position = tuple[Longitude, Latitude]


class GeoPoint(BaseModel):
    """A WGS84 coordinate. Latitude/longitude keys are used (not GeoJSON) because mobile GPS APIs emit them."""

    latitude: Latitude = Field(examples=[27.6710])
    longitude: Longitude = Field(examples=[85.4298])

    def to_wkb(self) -> WKBElement:
        return from_shape(Point(self.longitude, self.latitude), srid=SRID)


class GeoJSONPolygon(BaseModel):
    type: Literal["Polygon"] = "Polygon"
    coordinates: list[list[Position]] = Field(
        description="Linear rings of [longitude, latitude]; first ring is the exterior and must be closed.",
        examples=[[[[85.4268, 27.6690], [85.4328, 27.6690], [85.4328, 27.6730], [85.4268, 27.6730], [85.4268, 27.6690]]]],
    )

    @field_validator("coordinates")
    @classmethod
    def _valid_polygon(cls, rings: list[list[Position]]) -> list[list[Position]]:
        if not rings:
            raise ValueError("polygon needs at least one ring")
        for ring in rings:
            if len(ring) < 4:
                raise ValueError("each ring needs at least 4 positions")
            if tuple(ring[0]) != tuple(ring[-1]):
                raise ValueError("each ring must be closed (first position == last position)")
        poly = Polygon(rings[0], rings[1:])
        if not poly.is_valid or poly.area == 0:
            raise ValueError("polygon is invalid (self-intersecting or zero area)")
        return rings

    def to_wkb(self) -> WKBElement:
        return from_shape(Polygon(self.coordinates[0], self.coordinates[1:]), srid=SRID)


class GeoJSONLineString(BaseModel):
    type: Literal["LineString"] = "LineString"
    coordinates: list[Position] = Field(
        min_length=2,
        description="Ordered [longitude, latitude] vertices of the expected corridor.",
        examples=[[[85.3780, 28.2775], [85.3450, 28.1600], [85.2970, 28.1110]]],
    )

    def to_wkb(self) -> WKBElement:
        return from_shape(LineString(self.coordinates), srid=SRID)


def _shape(value: Any):
    if isinstance(value, (WKBElement, WKTElement)):
        return to_shape(value)
    return None


def _point_from_db(value: Any) -> Any:
    shp = _shape(value)
    if shp is not None:
        return {"latitude": shp.y, "longitude": shp.x}
    return value


def _geojson_from_db(value: Any) -> Any:
    shp = _shape(value)
    if shp is not None:
        geo = mapping(shp)
        return {"type": geo["type"], "coordinates": geo["coordinates"]}
    return value


# Output types: accept either a DB geometry or already-serialised data.
PointOut = Annotated[GeoPoint, BeforeValidator(_point_from_db)]
PolygonOut = Annotated[GeoJSONPolygon, BeforeValidator(_geojson_from_db)]
LineStringOut = Annotated[GeoJSONLineString, BeforeValidator(_geojson_from_db)]
